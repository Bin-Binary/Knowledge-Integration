import os
import asyncio
import time
import uuid
import logging
from pathlib import Path
from typing import Any, AsyncIterator, Dict, Optional, Tuple

from langchain_core.messages import AnyMessage, HumanMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph.message import RemoveMessage

from config import load_business_config, AgentSystemConfig
from schemas import AgentBusinessConfig, StreamEvent
from protocols import (
    ContextWindowGuardProtocol,
    MemoryCommitterProtocol,
    HumanApprovalGateProtocol,
    InputSanitizerProtocol,
    RawPayloadRepairerProtocol,
)
from infra import (
    bind_observability_context,
    reset_observability_context,
    setup_global_observability_logging,
)
from infra.checkpoint import DeferredCheckpointSaver
from infra.observability.token_usage import TokenUsageRecorder
from infra.sanitization_pipeline import (
    InputSanitizationPipeline,
    LenientJsonPayloadRepairer,
)
from app.container import assemble_dual_graphs, build_user_memory_store

logger = logging.getLogger(__name__)


class AgentApplication:
    """生产环境 Agent 运行时门面：负责入站清洗、可观测上下文绑定与双模状态图驱动"""

    def __init__(
        self,
        sys_cfg: AgentSystemConfig,
        biz_cfg: AgentBusinessConfig,
        checkpointer: Optional[Any] = None,
        context_guard: Optional[ContextWindowGuardProtocol] = None,
        approval_gate: Optional[HumanApprovalGateProtocol] = None,
        memory_committer: Optional[MemoryCommitterProtocol] = None,
    ) -> None:
        self.sys_cfg = sys_cfg
        self.biz_cfg = biz_cfg
        setup_global_observability_logging(
            log_level=self.sys_cfg.server.log_level,
            enable_verbose=self.sys_cfg.server.enable_verbose_error_logs,
        )
        self.sanitizer: InputSanitizerProtocol = InputSanitizationPipeline()
        self.payload_repairer: RawPayloadRepairerProtocol = LenientJsonPayloadRepairer()
        self.checkpointer = checkpointer or DeferredCheckpointSaver()
        self._meta_writer: Optional[Any] = None
        self._ckpt_gc: Any = None

        self.graph, self.streaming_graph, self._mcp_manager = assemble_dual_graphs(
            sys_cfg=sys_cfg,
            biz_cfg=biz_cfg,
            checkpointer=self.checkpointer,
            context_guard=context_guard,
            approval_gate=approval_gate,
            memory_committer=memory_committer,
        )

    def bind_checkpointer(self, saver: BaseCheckpointSaver[Any]) -> None:
        """把 lifespan 打开的真实检查点后端绑定到图已持有的代理句柄（无需重编译图）"""
        if isinstance(self.checkpointer, DeferredCheckpointSaver):
            self.checkpointer.bind(saver)
            return
        logger.warning(
            "[Checkpoint] 已注入外部 checkpointer(%s)，忽略 lifespan 后端绑定。",
            type(self.checkpointer).__name__,
        )

    async def _atrim_history(self, config: Dict[str, Any]) -> list[AnyMessage]:
        """D9 轮次裁剪：保留最近 keep_recent_turns 轮，更早消息用 RemoveMessage 显式移除"""
        thread_cfg = self.sys_cfg.execution_budget.thread
        if not thread_cfg.trim_on_each_turn:
            return []
        try:
            snapshot = await self.graph.aget_state(config)
        except Exception as exc:
            logger.warning("[Checkpoint] 读取线程历史失败，跳过本轮裁剪: %s", exc)
            return []
        history = list((getattr(snapshot, "values", None) or {}).get("messages") or [])
        keep = thread_cfg.keep_recent_turns * 2
        if len(history) <= keep:
            return []
        dropped = history[:-keep]
        removed = 0
        updates: list[AnyMessage] = []
        for msg in dropped:
            msg_id = getattr(msg, "id", None)
            if msg_id:
                updates.append(RemoveMessage(id=msg_id))
                removed += 1
        logger.info(
            "[ContextTrim] thread=%s history=%d keep=%d removed=%d",
            config.get("configurable", {}).get("thread_id"),
            len(history),
            keep,
            removed,
        )
        return updates

    def _session_meta_writer(self) -> Optional[Any]:
        """惰性构建会话元数据写入器：复用 SessionVaultPool 的合并写入语义，失败即静默降级"""
        if self._meta_writer is not None:
            return self._meta_writer
        kn_cfg = self.sys_cfg.internal_knowledge
        if not kn_cfg.enabled or not kn_cfg.runtime_memory_root:
            return None
        try:
            from components.internal_knowledge.memory import SessionVaultPool

            self._meta_writer = SessionVaultPool(runtime_root=kn_cfg.runtime_memory_root)
        except Exception:
            logger.debug("[TokenUsage] 会话元数据写入器构建失败，跳过落盘", exc_info=True)
            return None
        return self._meta_writer

    def _finalize_token_telemetry(self, session_id: str, wall_ms: Optional[int] = None) -> None:
        """轮次收口：落一条 Token 汇总痕迹，并把累计指标合并写入 _session_meta.json"""
        try:
            summary = TokenUsageRecorder.shared().finalize(session_id, wall_ms=wall_ms)
        except Exception:
            logger.debug("[TokenUsage] 会话汇总失败已忽略 session=%s", session_id, exc_info=True)
            return
        if not summary.get("llm_calls"):
            return
        writer = self._session_meta_writer()
        if writer is None:
            return
        try:
            writer.update_session_meta(session_id, **summary)
        except Exception:
            logger.debug("[TokenUsage] 会话元数据落盘失败已忽略 session=%s", session_id, exc_info=True)

    def _maybe_collect_checkpoints(self, session_id: str) -> None:
        """会话完成后触发一次性检查点回收：仅当库体积超阈值时才真正做裁剪与 VACUUM"""
        try:
            if self._ckpt_gc is None:
                from infra.maintenance import build_checkpoint_gc

                self._ckpt_gc = build_checkpoint_gc(self.sys_cfg.execution_budget.checkpoint) or False
            gc = self._ckpt_gc
            if not gc:
                return
            gc.maybe_collect(session_id)
        except Exception:
            logger.debug("[CheckpointGc] 会话收口回收失败已忽略 session=%s", session_id, exc_info=True)

    @classmethod
    def from_config_files(
        cls,
        sys_config_path: Optional[str | Path] = None,
        intent_catalog_path: Optional[str | Path] = None,
        route_catalog_path: Optional[str | Path] = None,
        mcp_manager: Optional[Any] = None,
        **kwargs: Any,
    ) -> "AgentApplication":
        sys_path = sys_config_path or os.getenv("AGENT_CONFIG_PATH", "config/agent_settings.json")
        intent_path = intent_catalog_path or os.getenv("AGENT_INTENT_CATALOG_PATH", "config/intent_catalog.json")
        route_path = route_catalog_path or os.getenv("AGENT_ROUTE_CATALOG_PATH", "config/route_catalog.json")

        instance = cls(
            sys_cfg=AgentSystemConfig.load_from_json(sys_path),
            biz_cfg=load_business_config(intent_path=intent_path, route_path=route_path),
            **kwargs,
        )
        if mcp_manager is not None:
            instance._mcp_manager = mcp_manager
        return instance

    def _prepare_turn(
        self,
        session_id: str,
        user_message: str,
        user_profile: Optional[Dict[str, Any]] = None,
        trace_id: Optional[str] = None,
        tenant_id: Optional[str] = None,
        user_id: Optional[str] = None,
    ) -> Tuple[str, Dict[str, Any], Dict[str, Any]]:
        """统一生成追踪 ID、图配置与初始轮次状态"""
        tid = trace_id or f"tr_{uuid.uuid4().hex[:16]}"
        clean_message = self.sanitizer.sanitize(user_message)
        config = {"configurable": {"thread_id": session_id}}
        profile_payload: Dict[str, Any] = dict(user_profile or {})
        clean_user = (user_id or "").strip()
        clean_tenant = (tenant_id or "default").strip() or "default"
        if clean_user:
            l3_store = build_user_memory_store(self.sys_cfg)
            if l3_store is not None:
                l3_facts = l3_store.profile_view(clean_tenant, clean_user)
                if l3_facts:
                    profile_payload["l3_facts"] = l3_facts
        initial_state: Dict[str, Any] = {
            "session_id": session_id,
            "trace_id": tid,
            "user_profile": profile_payload,
            "messages": [HumanMessage(content=clean_message)],
            "intent_result": None,
            "route_decision": None,
            "final_response": None,
            "rag_context": None,
            "window_metrics": None,
            "failure_context": None,
            "recovery_outcome": None,
            "is_terminal": False,
            "_recovery_attempts": 0,
            "_last_failed_node": None,
        }
        if not clean_user:
            logger.warning(
                "[L3Memory] 本轮请求未携带 user_id，用户级记忆（L3）读写已自动关闭；session_id=%s",
                session_id,
            )
        return tid, config, initial_state

    async def _aprepare_turn(
        self,
        session_id: str,
        user_message: str,
        user_profile: Optional[Dict[str, Any]] = None,
        trace_id: Optional[str] = None,
        tenant_id: Optional[str] = None,
        user_id: Optional[str] = None,
    ) -> Tuple[str, Dict[str, Any], Dict[str, Any]]:
        """异步轮次准备：在同步版本基础上叠加线程历史裁剪指令"""
        tid, config, initial_state = self._prepare_turn(
            session_id, user_message, user_profile, trace_id, tenant_id, user_id
        )
        trims = await self._atrim_history(config)
        if trims:
            initial_state["messages"] = [*trims, *initial_state["messages"]]
        return tid, config, initial_state

    def invoke_turn(
        self,
        session_id: str,
        user_message: str,
        user_profile: Optional[Dict[str, Any]] = None,
        trace_id: Optional[str] = None,
        is_verbose: Optional[bool] = None,
        tenant_id: Optional[str] = None,
        user_id: Optional[str] = None,
    ) -> dict:
        tid, config, payload = self._prepare_turn(
            session_id, user_message, user_profile, trace_id, tenant_id, user_id
        )
        started = time.perf_counter()
        tokens = bind_observability_context(
            trace_id=tid,
            session_id=session_id,
            is_verbose=is_verbose,
            tenant_id=tenant_id,
            user_id=user_id,
        )
        try:
            return self.graph.invoke(payload, config=config)
        finally:
            self._finalize_token_telemetry(session_id, int((time.perf_counter() - started) * 1000))
            self._maybe_collect_checkpoints(session_id)
            reset_observability_context(tokens)

    async def ainvoke_turn(
        self,
        session_id: str,
        user_message: str,
        user_profile: Optional[Dict[str, Any]] = None,
        trace_id: Optional[str] = None,
        is_verbose: Optional[bool] = None,
        tenant_id: Optional[str] = None,
        user_id: Optional[str] = None,
    ) -> dict:
        tid, config, payload = await self._aprepare_turn(
            session_id, user_message, user_profile, trace_id, tenant_id, user_id
        )
        started = time.perf_counter()
        tokens = bind_observability_context(
            trace_id=tid,
            session_id=session_id,
            is_verbose=is_verbose,
            tenant_id=tenant_id,
            user_id=user_id,
        )
        try:
            return await self.graph.ainvoke(payload, config=config)
        finally:
            self._finalize_token_telemetry(session_id, int((time.perf_counter() - started) * 1000))
            await asyncio.to_thread(self._maybe_collect_checkpoints, session_id)
            reset_observability_context(tokens)

    async def astream_turn(
        self,
        session_id: str,
        user_message: str,
        user_profile: Optional[Dict[str, Any]] = None,
        trace_id: Optional[str] = None,
        is_verbose: Optional[bool] = None,
        tenant_id: Optional[str] = None,
        user_id: Optional[str] = None,
    ) -> AsyncIterator[StreamEvent]:
        tid, config, payload = await self._aprepare_turn(
            session_id, user_message, user_profile, trace_id, tenant_id, user_id
        )
        progress_queue: asyncio.Queue[Dict[str, Any]] = asyncio.Queue()
        obs_tokens = bind_observability_context(
            trace_id=tid,
            session_id=session_id,
            is_verbose=is_verbose,
            stream_queue=progress_queue,
            tenant_id=tenant_id,
            user_id=user_id,
        )
        merged_queue: asyncio.Queue[Tuple[str, Any]] = asyncio.Queue()

        async def _pump_graph() -> None:
            try:
                async for item in self.streaming_graph.astream(
                    payload, config=config, stream_mode=["custom", "updates"]
                ):
                    await merged_queue.put(("graph", item))
                await merged_queue.put(("done", None))
            except Exception as exc:
                await merged_queue.put(("error", exc))

        async def _pump_progress() -> None:
            try:
                while True:
                    item = await progress_queue.get()
                    await merged_queue.put(("progress", item))
            except asyncio.CancelledError:
                return

        graph_task = asyncio.create_task(_pump_graph())
        progress_task = asyncio.create_task(_pump_progress())
        has_streamed_tokens = False
        has_realtime_telemetry = False
        turn_start_ts = asyncio.get_running_loop().time()
        idle_ticks = 0
        try:
            while True:
                try:
                    source, data = await asyncio.wait_for(merged_queue.get(), timeout=300.0)
                    idle_ticks = 0
                except asyncio.TimeoutError:
                    idle_ticks += 1
                    elapsed_sec = int(asyncio.get_running_loop().time() - turn_start_ts)
                    yield StreamEvent(
                        event="step",
                        data={
                            "content": f"智能体正在深度推理与并行处理中（已耗时 {elapsed_sec}s）...",
                            "phase": "heartbeat",
                            "elapsed_sec": elapsed_sec,
                            "idle_ticks": idle_ticks,
                        },
                    )
                    continue

                if source == "progress":
                    has_realtime_telemetry = True
                    step_payload: Dict[str, Any] = {
                        "content": data.get("message", ""),
                        "phase": data.get("phase", "running"),
                        "elapsed_sec": round(asyncio.get_running_loop().time() - turn_start_ts, 1),
                    }
                    # 透传额外结构化遥测字段（如 component / metadata 等）
                    for extra_key in ("elapsed_ms",  "plan_board"):
                        if extra_key in data and data[extra_key] is not None:
                            step_payload[extra_key] = data[extra_key]

                    yield StreamEvent(event="step", data=step_payload)

                elif source == "graph":
                    mode, chunk = data
                    if mode == "custom" and isinstance(chunk, dict):
                        chunk_type = chunk.get("type")
                        if chunk_type == "token":
                            has_streamed_tokens = True
                            yield StreamEvent(event="token", data={"content": chunk.get("content", "")})
                        elif chunk_type == "step":
                            # 若已通过实时遥测（DeepAgentGuardMiddleware）推送过细粒度进度，
                            # 跳过执行器收尾时批量回放的重复步骤，避免前端时间线出现双份卡片
                            if has_realtime_telemetry:
                                continue
                            yield StreamEvent(
                                event="step",
                                data={
                                    "content": chunk.get("thought", ""),
                                    "action": chunk.get("action", ""),
                                    "phase": "step_summary",
                                },
                            )
                    elif mode == "updates" and isinstance(chunk, dict):
                        if "__interrupt__" in chunk:
                            raw_int = chunk["__interrupt__"]
                            first = raw_int[0] if isinstance(raw_int, (list, tuple)) and raw_int else raw_int
                            int_val = getattr(first, "value", first)
                            yield StreamEvent(
                                event="approval_required",
                                data=int_val if isinstance(int_val, dict) else {"detail": int_val},
                            )
                            return

                        for delta in chunk.values():
                            if isinstance(delta, dict) and not has_streamed_tokens and delta.get("final_response"):
                                yield StreamEvent(event="token", data={"content": str(delta["final_response"])})
                                has_streamed_tokens = True

                elif source == "error":
                    raise data

                elif source == "done":
                    while not progress_queue.empty():
                        try:
                            rem = progress_queue.get_nowait()
                        except asyncio.QueueEmpty:
                            break
                        yield StreamEvent(
                            event="step",
                            data={
                                "content": rem.get("message", ""),
                                "phase": rem.get("phase", "running"),
                                "elapsed_sec": round(asyncio.get_running_loop().time() - turn_start_ts, 1),
                            },
                        )
                    yield StreamEvent(
                        event="done",
                        data={
                            "trace_id": tid,
                            "elapsed_sec": round(asyncio.get_running_loop().time() - turn_start_ts, 1),
                        },
                    )
                    break

        except Exception as exc:
            logger.error("[StreamTurnError] trace_id=%s session_id=%s error=%s", tid, session_id, exc, exc_info=True)
            yield StreamEvent(
                event="error",
                data={
                    "trace_id": tid,
                    "error_code": "STREAM_EXECUTION_ERROR",
                    "message": "流式响应生成过程中发生异常，请稍后重试。",
                },
            )
        finally:
            graph_task.cancel()
            progress_task.cancel()
            await asyncio.gather(graph_task, progress_task, return_exceptions=True)
            self._finalize_token_telemetry(
                session_id, int((asyncio.get_running_loop().time() - turn_start_ts) * 1000)
            )
            await asyncio.to_thread(self._maybe_collect_checkpoints, session_id)
            reset_observability_context(obs_tokens)
