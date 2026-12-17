# components/planning/strategies/dag_planner.py
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Sequence

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool

from components.planning.prompts import (
    build_dag_planner_system_prompt, build_early_submit_prompt,
    build_linear_chain_reject_prompt, build_plan_submit_protocol_prompt,
    build_probe_exhausted_prompt, build_replan_user_prompt,
)
from components.planning.registry import PlannerStrategyRegistry
from protocols import PlannerProtocol
from schemas import AgentStep, RouteContext
from schemas.plan import ExecutionPlan

logger = logging.getLogger(__name__)

_FOLD_STUB_CHARS = 160
_KEEP_RECENT_OBS = 2


@PlannerStrategyRegistry.register("cybernetic_dag", description="高并发DAG规划策略", priority=10)
class CyberneticDagPlanner(PlannerProtocol):
    """纯粹的 PlannerProtocol 策略实现：支持前置扁平展开 Skill SOP 与轻量思考，最终强约束输出 ExecutionPlan"""
    def __init__(self, *, llm_client: Any, available_workers: Dict[str, str],
                 available_skills: Optional[Dict[str, str]] = None, tools: Sequence[BaseTool] = (),
                 max_probe_rounds: int = 3, max_probe_obs_chars: int = 3000,
                 max_context_bytes: int = 49152, max_concurrency: int = 4) -> None:
        if not available_workers:
            raise ValueError("CyberneticDagPlanner 初始化失败：available_workers 不能为空。")
        self._llm = llm_client
        self._workers = dict(available_workers)
        self._skills = dict(available_skills) if available_skills else {}
        self._tools = list(tools)
        self._structured_output = ExecutionPlan.to_prompt_guide()
        self._max_probe_rounds = max(0, min(int(max_probe_rounds), 4))
        self._max_probe_obs_chars = max(200, int(max_probe_obs_chars))
        self._max_context_bytes = max(1024, int(max_context_bytes))
        self._max_concurrency = max(1, int(max_concurrency))
    @staticmethod
    def _compute_parallel_width(plan: ExecutionPlan) -> int:
        """计算 DAG 的最大并行宽度（同一深度层最多可并行执行的步骤数）。宽度=1 表示纯线性链。"""
        depth_map: Dict[int, int] = {}
        if not plan.steps:
            return 0
        for step in sorted(plan.steps, key=lambda s: s.step_id):
            deps = [depth_map[d] for d in step.depends_on if d in depth_map]
            depth_map[step.step_id] = (max(deps) + 1) if deps else 0
        layer_counts: Dict[int, int] = {}
        for depth in depth_map.values(): layer_counts[depth] = layer_counts.get(depth, 0) + 1
        return max(layer_counts.values()) if layer_counts else 1
    def apply_budget(self, *, max_rounds: int, max_concurrency: Optional[int] = None,
                     max_probe_obs_chars: Optional[int] = None,
                     max_context_bytes: Optional[int] = None) -> None:
        """相位 1 粗键预算：收紧探测轮次上界并同步观测限流与上下文预算（D14）"""
        self._max_probe_rounds = max(0, min(self._max_probe_rounds, int(max_rounds), 4))
        if max_concurrency is not None: self._max_concurrency = max(1, int(max_concurrency))
        if max_probe_obs_chars is not None: self._max_probe_obs_chars = max(200, int(max_probe_obs_chars))
        if max_context_bytes is not None: self._max_context_bytes = max(1024, int(max_context_bytes))
    def _build_system_prompt(self, *, active_tools: Sequence[BaseTool]) -> str:
        return build_dag_planner_system_prompt(
            structured_output=self._structured_output, workers=self._workers, skills=self._skills,
            tool_names=[t.name for t in active_tools], max_probe_rounds=self._max_probe_rounds,
            max_concurrency=self._max_concurrency,
        )
    async def _invoke_probe_tool(self, tool_obj: BaseTool, t_name: str, args: Dict[str, Any]) -> str:
        """执行单个探针工具（优先协程），异常统一降级为可喂回模型的观察文本"""
        try:
            obs = (await tool_obj.ainvoke(args) if getattr(tool_obj, "coroutine", None) is not None
                   else tool_obj.invoke(args))
        except Exception as exc:
            return f"Tool '{t_name}' execution failed: {exc}"
        return str(obs)[:self._max_probe_obs_chars]
    def _fold_probe_observations(self, messages: List[BaseMessage]) -> int:
        """原位折叠：观察总量超上下文预算时，把旧观察替换为摘要占位（保留 tool_call_id 配对不变量）"""
        total = sum(len(str(m.content)) for m in messages if isinstance(m, ToolMessage))
        if total <= self._max_context_bytes:
            return total
        indices = [i for i, m in enumerate(messages) if isinstance(m, ToolMessage)]
        for index in indices[:-_KEEP_RECENT_OBS]:
            old = messages[index]
            messages[index] = ToolMessage(
                content=f"[已折叠的探针观察·{old.name}] " + str(old.content)[:_FOLD_STUB_CHARS],
                tool_call_id=old.tool_call_id, name=old.name,
            )
        folded = sum(len(str(m.content)) for m in messages if isinstance(m, ToolMessage))
        logger.info("[CyberneticDagPlanner] 探针观察原位折叠：%d -> %d 字节", total, folded)
        return folded
    @staticmethod
    def _sanitize_messages(messages: List[BaseMessage]) -> List[BaseMessage]:
        """兜底净化：剔除无应答的 tool_calls 及其孤立的 ToolMessage，保证消息配对结构合法"""
        paired = {m.tool_call_id for m in messages if isinstance(m, ToolMessage)}
        live_ids: set[str] = set()
        kept: List[BaseMessage] = []
        for msg in messages:
            calls = getattr(msg, "tool_calls", None) or []
            if calls:
                call_ids = {c.get("id") for c in calls}
                if not call_ids <= paired:
                    continue
                live_ids |= call_ids
            kept.append(msg)
        return [m for m in kept if not isinstance(m, ToolMessage) or m.tool_call_id in live_ids]
    def _accept_or_reject(self, plan: ExecutionPlan, *, turn: int, total_turns: int, tc_id: str,
                          messages: List[BaseMessage], plan_tool_name: str) -> Optional[ExecutionPlan]:
        """校验交卷计划：纯线性链打回重规划，否则记录宽度日志并返回计划"""
        width = self._compute_parallel_width(plan)
        if width <= 1 and len(plan.steps) > 3 and turn < total_turns:
            logger.warning("[CyberneticDagPlanner] Turn #%d 计划并行宽度=%d（%d步骤线性链），要求重新规划",
                           turn, width, len(plan.steps))
            messages.append(ToolMessage(
                content=build_linear_chain_reject_prompt(width=width, step_count=len(plan.steps),
                                                         max_concurrency=self._max_concurrency),
                tool_call_id=tc_id, name=plan_tool_name))
            return None
        if width <= 1 and len(plan.steps) > 3:
            logger.warning("[CyberneticDagPlanner] Turn #%d 线性链计划被接受（已达最大轮次）width=%d steps=%d",
                           turn, width, len(plan.steps))
        else:
            logger.info("[CyberneticDagPlanner] Turn #%d 计划并行宽度=%d steps=%d",
                        turn, width, len(plan.steps))
        return plan
    async def _generate_plan(self, user_prompt: str, *, allow_tools: bool = True) -> ExecutionPlan:
        active_tools = list(self._tools) if allow_tools else []
        probe_rounds = self._max_probe_rounds if active_tools else 0
        sys_prompt = self._build_system_prompt(active_tools=active_tools)
        raw_model = getattr(self._llm, "chat_model", self._llm)
        all_tools = [*active_tools, ExecutionPlan]
        tool_map = {t.name: t for t in active_tools}
        plan_tool_name = ExecutionPlan.__name__
        skill_nudge = (
            "\n【强制前置动作】：若《可用标准规程花名册》中有匹配当前任务的规程，本轮必须优先调用 `skill__read_doc` 读取规程与关键子契约后再规划！"
            if (active_tools and self._skills and any(t.name.startswith("skill__") for t in active_tools))
            else ""
        )
        messages: List[BaseMessage] = [
            SystemMessage(content=sys_prompt + build_plan_submit_protocol_prompt(plan_tool_name)),
            HumanMessage(content=user_prompt + skill_nudge),
        ]
        # 探测轮次 + 2 轮强制交卷/自愈缓冲轮次；观察字节预算超限时提前交卷
        total_turns = probe_rounds + 2
        obs_bytes = 0
        early_submitted = False
        for turn in range(1, total_turns + 1):
            if not early_submitted and obs_bytes >= self._max_context_bytes:
                early_submitted = True
                logger.warning("[CyberneticDagPlanner] 探针观察累计 %d 字节已达预算 %d，触发提前交卷",
                               obs_bytes, self._max_context_bytes)
                messages.append(HumanMessage(content=build_early_submit_prompt(plan_tool_name)))
            is_force_submit = early_submitted or turn > probe_rounds
            if is_force_submit and turn == probe_rounds + 1:
                messages.append(HumanMessage(content=build_probe_exhausted_prompt(plan_tool_name)))
            bound_llm = (raw_model.bind_tools([ExecutionPlan], tool_choice="required")
                         if is_force_submit else raw_model.bind_tools(all_tools))
            ai_msg = await bound_llm.ainvoke(messages)
            tool_calls = getattr(ai_msg, "tool_calls", None) or []
            if not tool_calls:
                logger.warning("[CyberneticDagPlanner] Turn #%d 未触发工具调用，转入结构化输出兜底", turn)
                method = getattr(self._llm, "method", None)
                build_kw = {"method": method} if method is not None else {}
                return await raw_model.with_structured_output(ExecutionPlan, **build_kw).ainvoke(
                    [*self._sanitize_messages(messages),
                     HumanMessage(content=f"请立即输出合法的 {plan_tool_name} JSON。")])
            logger.info("[CyberneticDagPlanner] Turn #%d 调用工具: %s", turn,
                        [tc.get("name") for tc in tool_calls])
            messages.append(ai_msg)
            # 1. 先执行本轮所有普通探针工具（观察文本按 max_probe_obs_chars 限流）
            plan_calls = []
            for idx, tc in enumerate(tool_calls):
                t_name = tc.get("name", "")
                tc_id = tc.get("id") or f"tc_{turn}_{idx}_{t_name}"
                if t_name == plan_tool_name:
                    plan_calls.append((tc_id, tc.get("args") or {}))
                    continue
                tool_obj = tool_map.get(t_name)
                obs = (await self._invoke_probe_tool(tool_obj, t_name, tc.get("args") or {})
                       if tool_obj is not None else f"Tool '{t_name}' not available")
                messages.append(ToolMessage(content=obs, tool_call_id=tc_id, name=t_name))
                obs_bytes += len(obs)
            # 2. 原位折叠历史观察，控制规划期上下文体积（不破坏消息配对）
            self._fold_probe_observations(messages)
            # 3. 再校验交卷工具 ExecutionPlan，失败时记录详细日志并喂回模型自愈修正
            for tc_id, t_args in plan_calls:
                try:
                    accepted = self._accept_or_reject(
                        ExecutionPlan.model_validate(t_args), turn=turn, total_turns=total_turns,
                        tc_id=tc_id, messages=messages, plan_tool_name=plan_tool_name)
                    if accepted is not None:
                        return accepted
                except Exception as val_err:
                    logger.warning("[CyberneticDagPlanner] Turn #%d ExecutionPlan 校验失败: %s", turn, val_err)
                    obs = f"ExecutionPlan 参数校验失败，请修正后重新调用 {plan_tool_name}：{val_err}"
                    messages.append(ToolMessage(content=obs, tool_call_id=tc_id, name=plan_tool_name))
        raise RuntimeError(f"CyberneticDagPlanner 超过最大探测轮次 ({total_turns} 轮) 仍未生成有效 ExecutionPlan")
    async def create_plan(self, context: RouteContext) -> ExecutionPlan:
        prompt_parts = [f"【用户总体目标】\n{context.current_input}"]
        if context.rag_context:
            prompt_parts.append(f"【前置知识库与规程参考】\n{context.rag_context}")
        return await self._generate_plan("\n\n".join(prompt_parts), allow_tools=True)
    async def replan(
        self,
        context: RouteContext,
        original_plan: ExecutionPlan,
        completed_steps: List[AgentStep],
        error_reason: str,
    ) -> ExecutionPlan:
        done_lines = [f"- {s.thought} ({s.action}): {s.observation}" for s in completed_steps]
        next_step_id = max((s.step_id for s in original_plan.steps), default=0) + 1
        user_prompt = build_replan_user_prompt(
            goal=original_plan.goal,
            completed_lines=done_lines,
            error_reason=error_reason,
            rag_context=context.rag_context,
            next_step_id=next_step_id,
        )
        new_plan = await self._generate_plan(user_prompt, allow_tools=False)
        return new_plan.model_copy(
            update={
                "is_replan": True,
                "replan_count": original_plan.replan_count + 1,
                "plan_version": original_plan.plan_version + 1,
            }
        )