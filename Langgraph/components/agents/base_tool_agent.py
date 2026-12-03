# /components/agents/tool_agents.py
import asyncio
import json
import platform
import logging
from abc import ABC
from typing import Any, AsyncIterator, Dict, List, Optional

from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool
from langgraph.types import interrupt

from protocols import AgentProtocol
from protocols.llm import ToolCallingLLMProtocol
from protocols.integration import ToolRegistryProtocol
from schemas import (
    RouteContext,
    RouteDecision,
    AgentResponse,
    AgentStatus,
    AgentStep,
    AgentToken,
)
from infra import log_execution, emit_component_status

logger = logging.getLogger(__name__)

_MAX_TOOL_ROUNDS = 30


class BaseToolCallingAgent(AgentProtocol, ABC):
    """
    通用 ReAct 工具调用抽象基类：
    1. 封装按 agent_id 隔离的工具集懒加载；
    2. 驱动多轮 Function Calling 工具执行循环；
    3. 自动识别 requires_approval=True 元数据并触发 LangGraph interrupt() 审批挂起；
    4. 提供 _extra_system_blocks() 钩子供子类按需注入领域元数据。
    """

    _system_prompt: str = (
        "你是一个专业、严谨的工具执行器。请主动调用已绑定的工具完成任务，"
        "获取真实执行输出后整理清晰、客观的结果摘要返回。"
    )
    _max_tool_rounds: int = _MAX_TOOL_ROUNDS
    
    def __init__(
        self,
        llm_client: ToolCallingLLMProtocol,
        tool_registry: Optional[ToolRegistryProtocol] = None,
    ) -> None:
        self._llm = llm_client
        self._tool_registry = tool_registry
        self._bound_tools: Optional[List[BaseTool]] = None

    async def _ensure_tools_bound(self) -> List[BaseTool]:
        """按需拉取当前 agent_id 隔离后的工具集（首次拉取后复用缓存）"""
        if self._bound_tools is not None:
            return self._bound_tools

        if self._tool_registry is None:
            self._bound_tools = []
            return self._bound_tools

        try:
            self._bound_tools = await self._tool_registry.get_tools_for_agent(self.agent_id)
            logger.info(
                "[%s] 已拉取 %d 个隔离工具",
                type(self).__name__,
                len(self._bound_tools),
            )
        except Exception as exc:
            logger.warning(
                "[%s] 工具拉取失败，降级为空工具集: %s",
                type(self).__name__,
                exc,
            )
            self._bound_tools = []

        return self._bound_tools

    def _extra_system_blocks(self, context: RouteContext) -> List[str]:
        """子类扩展钩子：按需向系统提示词追加额外上下文块"""
        _ = context
        return []

    def _assemble_messages(self, context: RouteContext) -> List[Dict[str, str]]:
        os_hint = (
            f"【运行环境】当前操作系统为 {platform.system()}，请使用与该系统兼容的命令与路径格式。\n"
            "【工具选择规则】存在专用工具（如文件读写、批量读取、Git 操作）时必须优先调用专用工具，严禁通过通用 Shell 命令行变相替代。"
        )
        sys_parts: List[str] = [self._system_prompt, os_hint, *self._extra_system_blocks(context)]

        if context.rag_context:
            sys_parts.append(f"【内部知识库参考资料】\n{context.rag_context}")

        messages: List[Dict[str, str]] = [
            {"role": "system", "content": "\n\n".join(sys_parts)}
        ]
        for msg in context.safe_history:
            if msg.role in ("user", "assistant"):
                messages.append({"role": msg.role, "content": msg.content})

        messages.append({"role": "user", "content": context.current_input})
        return messages

    @staticmethod
    def _extract_ai_text(ai_msg: Any) -> str:
        content = getattr(ai_msg, "content", None)
        return str(content).strip() if content is not None else str(ai_msg).strip()

    @staticmethod
    def _check_approval_if_needed(
        tool_obj: BaseTool, tool_name: str, tool_args: Dict[str, Any]
    ) -> None:
        """若工具标记了 requires_approval=True，通过 LangGraph interrupt 触发人工审批挂起"""
        meta = getattr(tool_obj, "metadata", None) or {}
        if not meta.get("requires_approval"):
            return

        decision = interrupt(
            {
                "type": "tool_approval",
                "tool_name": tool_name,
                "tool_args": tool_args,
                "reason": f"工具 '{tool_name}' 属于受控高危操作，需要人工确认后方可执行。",
            }
        )
        if isinstance(decision, dict) and not decision.get("approved", False):
            raise PermissionError(f"人工审批拒绝执行工具 '{tool_name}'。")

    async def _run_tool_loop(
        self,
        context: RouteContext,
        tools: List[BaseTool],
    ) -> tuple[str, List[AgentStep], int]:
        """驱动多轮 Function Calling 工具执行循环（支持单轮多工具并发执行）"""
        if not isinstance(self._llm, ToolCallingLLMProtocol):
            raise TypeError(
                f"{type(self).__name__} 需要实现 ToolCallingLLMProtocol 的模型客户端，"
                f"当前为: {type(self._llm).__name__}"
            )

        tool_map: Dict[str, BaseTool] = {t.name: t for t in tools}
        messages: List[Any] = self._assemble_messages(context)
        steps: List[AgentStep] = []
        tool_calls_count = 0

        seen_calls: set[str] = set()
        for round_idx in range(1, self._max_tool_rounds + 1):
            ai_msg = await self._llm.generate_with_tools(messages, tools)
            messages.append(ai_msg)

            tool_calls = getattr(ai_msg, "tool_calls", None) or []
            if not tool_calls:
                return self._extract_ai_text(ai_msg), steps, tool_calls_count

            # 1. 顺序前置校验（去重拦截 + 审批 interrupt 护栏，避免并发触发 interrupt 导致状态错乱）
            results_by_idx: Dict[int, tuple[str, str]] = {}
            runnable_tasks: List[tuple[int, str, str, Dict[str, Any], BaseTool]] = []

            for idx, tc in enumerate(tool_calls):
                tc_name = tc.get("name", "")
                tc_args = tc.get("args") or {}
                tc_id = tc.get("id") or f"call_{round_idx}_{idx}_{tc_name}"
                tool_calls_count += 1

                call_sig = f"{tc_name}:{json.dumps(tc_args, sort_keys=True, ensure_ascii=False)}"
                if call_sig in seen_calls:
                    obs = f"[WARNING] 检测到重复调用相同的工具与参数 (`{tc_name}`)，请勿重复执行，直接基于已有信息总结或更换有效工具。"
                    results_by_idx[idx] = (f"拦截重复工具调用 `{tc_name}`", obs)
                    continue
                seen_calls.add(call_sig)

                target_tool = tool_map.get(tc_name)
                if target_tool is None:
                    results_by_idx[idx] = (f"工具 `{tc_name}` 校验失败", f"[ERROR] 工具 '{tc_name}' 未授权或不存在。")
                    continue

                self._check_approval_if_needed(target_tool, tc_name, tc_args)
                runnable_tasks.append((idx, tc_id, tc_name, tc_args, target_tool))

            # 2. 并发执行所有通过校验的工具调用
            async def _invoke_single(
                task_item: tuple[int, str, str, Dict[str, Any], BaseTool]
            ) -> tuple[int, str, str]:
                idx, _, tc_name, tc_args, target_tool = task_item
                emit_component_status(f"🔧 [`{self.agent_id}`] 正在调用工具 `{tc_name}`...\n")
                logger.info("[%s] 并发调用工具 '%s' | args=%s", type(self).__name__, tc_name, tc_args)
                try:
                    raw_obs = await target_tool.ainvoke(tc_args)
                    obs = (
                        raw_obs
                        if isinstance(raw_obs, str)
                        else json.dumps(raw_obs, ensure_ascii=False)
                    )
                except Exception as tool_exc:
                    if type(tool_exc).__name__ == "GraphInterrupt":
                        raise
                    obs = f"[TOOL_ERROR] 工具 '{tc_name}' 执行失败: {tool_exc}"
                return idx, f"调用工具 `{tc_name}`", obs

            if runnable_tasks:
                gathered = await asyncio.gather(*(_invoke_single(t) for t in runnable_tasks))
                for idx, thought_text, obs in gathered:
                    results_by_idx[idx] = (thought_text, obs)

            # 3. 严格按原始 tool_calls 顺序追加 AgentStep 与 ToolMessage
            for idx, tc in enumerate(tool_calls):
                tc_name = tc.get("name", "")
                tc_args = tc.get("args") or {}
                tc_id = tc.get("id") or f"call_{round_idx}_{idx}_{tc_name}"
                thought_text, obs = results_by_idx[idx]

                steps.append(
                    AgentStep(
                        step_index=len(steps) + 1,
                        thought=thought_text,
                        action=tc_name,
                        action_input=tc_args,
                        observation=obs[:2000],
                    )
                )
                messages.append(ToolMessage(content=obs, tool_call_id=tc_id))

        final_ai = await self._llm.generate_with_tools(messages, [])
        return self._extract_ai_text(final_ai), steps, tool_calls_count


    @log_execution("BaseToolCallingAgent.run")
    async def run(self, context: RouteContext, decision: RouteDecision) -> AgentResponse:
        _ = decision
        tools = await self._ensure_tools_bound()
        if not tools:
            return AgentResponse(
                status=AgentStatus.FAILED,
                final_answer=f"节点 '{self.agent_id}' 未分配任何可用工具，无法执行该操作。",
                error_message=f"No tools bound to {self.agent_id}",
            )

        try:
            final_text, steps, executed_count = await self._run_tool_loop(context, tools)
            if not steps:
                steps.append(
                    AgentStep(
                        step_index=1,
                        thought=f"已检查 {len(tools)} 个可用工具（无需调用），直接生成结果",
                        action="llm_direct_reply",
                    )
                )
            return AgentResponse(
                status=AgentStatus.COMPLETED,
                final_answer=final_text,
                steps=steps,
                metadata={
                    "agent_id": self.agent_id,
                    "tool_count": len(tools),
                    "executed_tool_calls": executed_count,
                },
            )
        except Exception as exc:
            if type(exc).__name__ == "GraphInterrupt":
                raise
            logger.error("[%s] 工具执行失败: %s", type(self).__name__, exc)
            return AgentResponse(
                status=AgentStatus.FAILED,
                final_answer=f"工具执行失败: {exc}",
                error_message=str(exc),
            )

    async def stream(
        self, context: RouteContext, decision: RouteDecision
    ) -> AsyncIterator[AgentStep | AgentToken | AgentResponse]:
        """流式适配：逐步吐出工具执行轨迹，最后输出完整响应块"""
        resp = await self.run(context, decision)
        for step in resp.steps:
            yield step
        if resp.final_answer:
            yield AgentToken(content=resp.final_answer)
        yield resp
