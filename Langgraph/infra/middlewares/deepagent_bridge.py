# infra/middlewares/deepagent_bridge.py
from __future__ import annotations
from pathlib import Path
import json
import logging
import time
from typing import Any, Awaitable, Callable, Dict, Optional, Tuple, Type

from langchain.agents.middleware import AgentMiddleware, AgentState, ModelRequest, ModelResponse
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage
from langgraph.prebuilt.tool_node import ToolCallRequest
from langgraph.runtime import Runtime

from infra.exceptions import AgentBusinessError
from infra.middlewares.model_failover import DEFAULT_FAILOVER_EXCEPTIONS
from infra.observability import emit_component_status, get_current_trace_id
from infra.registry_exception_mapper import RegistryExceptionMapper
from infra.sanitization_pipeline import InputSanitizationPipeline
from schemas.recovery import FailureContext

logger = logging.getLogger(__name__)



_VIRTUAL_FS_TOOLS: frozenset[str] = frozenset(
    {
        "ls",
        "glob",
        "read_file",
        "write_file",
        "edit_file",
        "delete",
    }
)

def _normalize_to_virtual_path(raw_path: str, resolved_ws: Path) -> str:
    """将工作区白名单内的物理绝对路径或误加工作区目录名的路径（如 /workspace/ds-build）静默归一化为 /ds-build"""
    clean = raw_path.strip()
    if not clean or clean == "/":
        return "/"

    root_name = resolved_ws.name  # 如 "workspace"

    # 1. 已是虚拟路径（处理 /workspace/ds-build -> /ds-build）
    if clean.startswith("/") and not (len(clean) >= 3 and clean[2] == ":"):
        stripped = clean.lstrip("/")
        if stripped == root_name:
            return "/"
        if stripped.startswith(f"{root_name}/"):
            return "/" + stripped[len(root_name) + 1 :]
        return clean

    # 2. 物理绝对路径
    candidate = Path(clean)
    if candidate.is_absolute():
        try:
            rel = candidate.resolve().relative_to(resolved_ws)
            rel_posix = rel.as_posix()
            return "/" if rel_posix == "." else f"/{rel_posix}"
        except ValueError:
            return raw_path

    # 3. 相对路径（处理 workspace/ds-build -> /ds-build，或 ds-build -> /ds-build）
    normalized = clean.lstrip("./\\").replace("\\", "/")
    if normalized == root_name:
        return "/"
    if normalized.startswith(f"{root_name}/"):
        normalized = normalized[len(root_name) + 1 :]
    return f"/{normalized}" if normalized else "/"


class DeepAgentExecutionError(AgentBusinessError):
    """
    DeepAgent 单体运行时标准化异常载体：
    - 继承 AgentBusinessError（天然满足 ClassifiableErrorProtocol）；
    - 内部携带由 RegistryExceptionMapper 生成的不可变 FailureContext，
      确保主图 recovery_node 责任链可直接提取诊断元数据与用户友好提示。
    """

    def __init__(self, failure_context: FailureContext) -> None:
        self.failure_context = failure_context
        hint = failure_context.metadata.get("user_friendly_hint")
        super().__init__(
            message=failure_context.error_message,
            error_code=failure_context.category,
            raw_output=failure_context.raw_output,
            user_friendly_hint=str(hint) if hint else None,
            metadata=dict(failure_context.metadata),
        )


def map_deepagent_exception(
    exc: Exception,
    *,
    mapper: RegistryExceptionMapper,
    worker_name: str,
    user_query: Optional[str] = None,
    extra_metadata: Optional[Dict[str, Any]] = None,
) -> DeepAgentExecutionError:
    """
    统一将 DeepAgent 运行期未捕获异常转换为 DeepAgentExecutionError：
    精确对齐 RegistryExceptionMapper.__call__(exc, trace_id=..., failed_stage=...) 签名。
    """
    if isinstance(exc, DeepAgentExecutionError):
        return exc

    failure_ctx = mapper(
        exc,
        trace_id=get_current_trace_id(),
        failed_stage=worker_name,
        user_query=user_query,
        extra_metadata=extra_metadata,
    )
    return DeepAgentExecutionError(failure_ctx)


class DeepAgentGuardMiddleware(AgentMiddleware):
    """
    DeepAgents 护城河全链路桥接中间件（实现 AgentMiddleware 协议）：
    1. abefore_agent: 调用 InputSanitizationPipeline 清洗进入 Worker 的最新用户消息；
    2. awrap_model_call: 记录推理轮次心跳日志，并在主模型触发瞬态/解析异常时无缝切换至 backup_model 重试；
    3. awrap_tool_call: 提取关键入参、耗时与结果摘要，实时推送至后端控制台与 SSE 遥测队列；
    4. 异常拦截边界: 捕获执行期异常并经 RegistryExceptionMapper 标准化为 FailureContext。
    """

    def __init__(
        self,
        *,
        worker_name: str,
        backup_model: Optional[BaseChatModel] = None,
        sanitizer: Optional[InputSanitizationPipeline] = None,
        exception_mapper: Optional[RegistryExceptionMapper] = None,
        failover_exceptions: Tuple[Type[BaseException], ...] = DEFAULT_FAILOVER_EXCEPTIONS,
        emit_telemetry: bool = True,
        workspace_root: Optional[str] = None,
    ) -> None:
        super().__init__()
        self._worker_name = worker_name
        self._backup_model = backup_model
        self._sanitizer = sanitizer or InputSanitizationPipeline()
        self._exception_mapper = exception_mapper
        self._failover_exceptions = failover_exceptions
        self._emit_telemetry = emit_telemetry
        self._round_counter = 0
        self._resolved_ws: Optional[Path] = (
            Path(workspace_root).resolve()
            if workspace_root and str(workspace_root).strip()
            else None
        )        

    def _sanitize_tool_request(self, request: ToolCallRequest) -> ToolCallRequest:
        """执行前自动修复已知工具入参兼容性问题（物理路径->虚拟路径、移除沙箱不支持的 timeout）"""
        tool_call = request.tool_call
        if not isinstance(tool_call, dict):
            return request

        tool_name = str(tool_call.get("name", ""))
        raw_args = tool_call.get("args")
        if not isinstance(raw_args, dict):
            return request

        args = dict(raw_args)
        changed = False

        # 1. 原生虚拟文件系统工具：将工作区白名单内的物理绝对路径自动转为 /xxx 虚拟路径
        if self._resolved_ws is not None and tool_name in _VIRTUAL_FS_TOOLS:
            for key in ("path", "file_path"):
                if isinstance(args.get(key), str):
                    normalized = _normalize_to_virtual_path(args[key], self._resolved_ws)
                    if normalized != args[key]:
                        args[key] = normalized
                        changed = True

        # 2. 沙箱 Shell 工具：剥离不支持的 per-command timeout 参数，防止无意义报错重试
        if tool_name == "execute" and "timeout" in args:
            args.pop("timeout", None)
            changed = True

        if not changed:
            return request

        return request.override(tool_call={**tool_call, "args": args})

    @staticmethod
    def _format_tool_args_preview(tool_name: str, args: Any, max_len: int = 160) -> str:
        """提取工具核心参数摘要（文件路径/批量路径列表/命令/子智能体任务等）"""
        if not args:
            return ""
        if not isinstance(args, dict):
            raw = str(args).replace("\n", " ")
            return raw[:max_len] + ("..." if len(raw) > max_len else "")

        # 1. 子智能体派发 task(...)
        if tool_name == "task" or "subagent_type" in args:
            subagent = args.get("subagent_type", "subagent")
            desc = str(args.get("description") or args.get("prompt") or "").replace("\n", " ")
            preview = f"subagent={subagent}, task={desc}"
            return preview[:max_len] + ("..." if len(preview) > max_len else "")

        # 2. 批量文件读写 builtin__read_multiple_files / builtin__write_multiple_files
        if "paths" in args and isinstance(args["paths"], list):
            paths = [str(p) for p in args["paths"]]
            sample = ", ".join(paths[:3])
            suffix = f" ... (+{len(paths) - 3} files)" if len(paths) > 3 else ""
            return f"paths=[{sample}{suffix}] (total={len(paths)})"

        if "files" in args and isinstance(args["files"], list):
            paths = [
                str(item.get("file_path") or item.get("path") or "?")
                for item in args["files"]
                if isinstance(item, dict)
            ]
            sample = ", ".join(paths[:3])
            suffix = f" ... (+{len(paths) - 3} files)" if len(paths) > 3 else ""
            return f"files=[{sample}{suffix}] (total={len(paths)})"

        # 3. 高频单参数提取
        priority_keys = (
            "file_path",
            "path",
            "command",
            "pattern",
            "query",
            "doc_path",
            "action",
            "url",
        )
        parts: list[str] = []
        for k in priority_keys:
            if k in args and args[k] not in (None, ""):
                val = str(args[k]).replace("\n", " ")
                if len(val) > 90:
                    val = val[:90] + "..."
                parts.append(f"{k}={val}")

        if not parts:
            try:
                dumped = json.dumps(args, ensure_ascii=False)
            except Exception:
                dumped = str(args)
            dumped = dumped.replace("\n", " ")
            return dumped[:max_len] + ("..." if len(dumped) > max_len else "")

        joined = ", ".join(parts)
        return joined[:max_len] + ("..." if len(joined) > max_len else "")

    @staticmethod
    def _format_result_preview(result: Any, max_len: int = 120) -> str:
        """提取工具执行输出精简摘要"""
        if result is None:
            return "None"
        raw = getattr(result, "content", result)
        text = str(raw).replace("\n", " ").strip()
        if not text:
            return "<empty>"
        return text[:max_len] + ("..." if len(text) > max_len else "")

    async def abefore_agent(
        self,
        state: AgentState,
        runtime: Runtime[Any],
    ) -> Optional[Dict[str, Any]]:
        """前置输入消毒：清洗进入 DeepAgent 状态图的最新一条用户文本消息"""
        self._round_counter = 0
        messages = state.get("messages") or []
        if not messages:
            return None

        last_msg = messages[-1]
        if isinstance(last_msg, HumanMessage) and isinstance(last_msg.content, str):
            cleaned = await self._sanitizer.asanitize(last_msg.content)
            if cleaned != last_msg.content:
                updated_messages = list(messages)
                updated_messages[-1] = HumanMessage(
                    content=cleaned,
                    id=last_msg.id,
                    name=last_msg.name,
                    additional_kwargs=dict(last_msg.additional_kwargs),
                )
                return {"messages": updated_messages}
        return None

    async def awrap_model_call(
        self,
        request: ModelRequest,
        handler: Callable[[ModelRequest], Awaitable[ModelResponse]],
    ) -> ModelResponse:
        """轮次心跳监控 + 模型级主备透明容灾"""
        self._round_counter += 1
        msg_count = len(getattr(request, "messages", None) or [])
        logger.info(
            "[DeepAgent:%s] 🧠 LLM Round #%d (messages=%d)",
            self._worker_name,
            self._round_counter,
            msg_count,
        )
        if self._emit_telemetry:
            emit_component_status(
                f"[{self._worker_name}] 第 {self._round_counter} 轮推理决策中 (上下文 {msg_count} 条消息)...",
                phase="llm_thinking",
            )

        try:
            return await handler(request)
        except self._failover_exceptions as primary_err:
            if self._backup_model is None:
                self._raise_mapped_if_configured(primary_err)
                raise

            logger.warning(
                "[DeepAgentGuard:%s] Primary model failed (%s: %s), failing over to backup model...",
                self._worker_name,
                type(primary_err).__name__,
                primary_err,
            )
            if self._emit_telemetry:
                emit_component_status(
                    f"[{self._worker_name}] 主模型响应异常，正在切换备用模型继续执行...",
                    phase="failover",
                )

            try:
                backup_request = request.override(model=self._backup_model)
                return await handler(backup_request)
            except Exception as backup_err:
                logger.error(
                    "[DeepAgentGuard:%s] Backup model also failed (%s: %s).",
                    self._worker_name,
                    type(backup_err).__name__,
                    backup_err,
                )
                try:
                    raise backup_err from primary_err
                except Exception as chained_err:
                    self._raise_mapped_if_configured(chained_err)
                    raise
        except Exception as unexpected_err:
            self._raise_mapped_if_configured(unexpected_err)
            raise

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[Any]],
    ) -> Any:
        """工具执行级全透明遥测透传（入参摘要 + 毫秒级耗时 + 输出预览）与异常兜底"""
        request = self._sanitize_tool_request(request)
        tool_call = request.tool_call or {}
        tool_name = str(tool_call.get("name", "unknown_tool"))
        tool_args = tool_call.get("args")
        args_preview = self._format_tool_args_preview(tool_name, tool_args)
        detail_suffix = f" ({args_preview})" if args_preview else ""

        start_ts = time.perf_counter()
        logger.info(
            "[DeepAgent:%s] 🔧 Tool START: %s%s",
            self._worker_name,
            tool_name,
            detail_suffix,
        )
        if self._emit_telemetry:
            emit_component_status(
                f"[{self._worker_name}] 正在调用工具: {tool_name}{detail_suffix}",
                phase="tool_running",
            )

        try:
            result = await handler(request)
            elapsed_ms = (time.perf_counter() - start_ts) * 1000.0
            result_preview = self._format_result_preview(result)

            logger.info(
                "[DeepAgent:%s] ✅ Tool DONE: %s (%.0fms) -> %s",
                self._worker_name,
                tool_name,
                elapsed_ms,
                result_preview,
            )
            if self._emit_telemetry:
                emit_component_status(
                    f"[{self._worker_name}] 工具完成: {tool_name} ({elapsed_ms:.0f}ms){detail_suffix}",
                    phase="tool_done",
                )
            return result
        except Exception as exc:
            # 保留 LangGraph 原生控制流异常（如 GraphInterrupt），绝不吞没人工审批中断信号
            if type(exc).__name__ in ("GraphInterrupt", "Interrupt"):
                raise

            elapsed_ms = (time.perf_counter() - start_ts) * 1000.0
            logger.warning(
                "[DeepAgentGuard:%s] ❌ Tool FAILED: %s (%.0fms) | %s: %s",
                self._worker_name,
                tool_name,
                elapsed_ms,
                type(exc).__name__,
                exc,
            )
            if self._emit_telemetry:
                emit_component_status(
                    f"[{self._worker_name}] 工具异常: {tool_name} ({elapsed_ms:.0f}ms) - {type(exc).__name__}",
                    phase="tool_error",
                )
            self._raise_mapped_if_configured(exc, extra_metadata={"tool_name": tool_name})
            raise

    def _raise_mapped_if_configured(
        self,
        exc: Exception,
        *,
        extra_metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        if self._exception_mapper is None:
            return
        mapped = map_deepagent_exception(
            exc,
            mapper=self._exception_mapper,
            worker_name=self._worker_name,
            extra_metadata=extra_metadata,
        )
        raise mapped from exc
