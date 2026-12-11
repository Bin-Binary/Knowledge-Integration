# components/planning/strategies/dag_planner.py
from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Sequence

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool

from components.planning.registry import PlannerStrategyRegistry
from protocols import PlannerProtocol
from schemas import AgentStep, RouteContext
from schemas.plan import ExecutionPlan

logger = logging.getLogger(__name__)


@PlannerStrategyRegistry.register(
    "cybernetic_dag",
    description="高并发DAG规划策略",
    priority=10,
)
class CyberneticDagPlanner(PlannerProtocol):
    """纯粹的 PlannerProtocol 策略实现：支持可选轻量思考/只读工具，最终强约束输出 ExecutionPlan"""

    def __init__(
        self,
        *,
        llm_client: Any,
        available_workers: Dict[str, str],
        tools: Sequence[BaseTool] = (),
        max_probe_rounds: int = 2,
    ) -> None:
        if not available_workers:
            raise ValueError("CyberneticDagPlanner 初始化失败：available_workers 不能为空。")
        self._llm = llm_client
        self._workers = dict(available_workers)
        self._tools = list(tools)
        self._structured_output = ExecutionPlan.to_prompt_guide()
        self._max_probe_rounds = max(0, min(max_probe_rounds, 3))

    def _build_system_prompt(self) -> str:
        structured_output = json.dumps(self._structured_output, ensure_ascii=False)
        workers_json = json.dumps(self._workers, ensure_ascii=False)
        tool_hint = (
            f"可用辅助工具（仅限思考与只读查阅，最多 {self._max_probe_rounds} 轮）：{[t.name for t in self._tools]}。\n"
            if self._tools
            else ""
        )
        return (
            "你是全局DAG任务规划专家（DAG Planner）。\n"
            f"你的任务是在**全局视角**进行任务拆解与异常重规划，直接输出结构化 {structured_output} 蓝图供下游并发调度。\n"
            f"可用原子执行器花名册（`assigned_node` 必须严格从中选取合法 ID）：{workers_json}\n"
            f"{tool_hint}"
            "【核心规则】：\n"
            "- Skill 即 SOP：若前置上下文命中规程（Skill），请扁平化展开嵌套子规程，依据其阶段契约拆解步骤；\n"
            "- 请合理利用思考工具（如有）；\n"
            "- 请合理规划每一步的粒度，独立子单元设为 `depends_on: []` 并行执行。"
        )

    async def _generate_plan(self, user_prompt: str, *, allow_tools: bool = True) -> ExecutionPlan:
        sys_prompt = self._build_system_prompt()
        raw_model = getattr(self._llm, "chat_model", self._llm)

        # 路径 A：无辅助工具或重规划阶段 -> 零循环往返，单次结构化推理直出
        if not allow_tools or not self._tools or self._max_probe_rounds == 0:
            if hasattr(self._llm, "generate_structured"):
                return await self._llm.generate_structured(
                    [
                        {"role": "system", "content": sys_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    ExecutionPlan,
                )
            structured_llm = raw_model.with_structured_output(ExecutionPlan)
            return await structured_llm.ainvoke(
                [SystemMessage(content=sys_prompt), HumanMessage(content=user_prompt)]
            )

        # 路径 B：有辅助工具（思考/只读 SOP 展开）-> 受限轮次微调后强类型收口
        tool_map = {t.name: t for t in self._tools}
        messages: List[BaseMessage] = [
            SystemMessage(content=sys_prompt),
            HumanMessage(content=user_prompt),
        ]

        for turn in range(1, self._max_probe_rounds + 1):
            ai_msg = await raw_model.bind_tools(self._tools).ainvoke(messages)
            messages.append(ai_msg)
            tool_calls = getattr(ai_msg, "tool_calls", None) or []
            if not tool_calls:
                break

            for tc in tool_calls:
                t_name = tc.get("name", "")
                t_args = tc.get("args") or {}
                tc_id = str(tc.get("id", f"tc_{turn}_{t_name}"))
                tool_obj = tool_map.get(t_name)
                if tool_obj is not None:
                    obs = (
                        await tool_obj.ainvoke(t_args)
                        if getattr(tool_obj, "coroutine", None) is not None
                        else tool_obj.invoke(t_args)
                    )
                else:
                    obs = f"Tool '{t_name}' not available"
                messages.append(ToolMessage(content=str(obs)[:4000], tool_call_id=tc_id, name=t_name))

        messages.append(HumanMessage(content="请基于以上信息，立即输出结构化 ExecutionPlan。"))
        structured_llm = raw_model.with_structured_output(ExecutionPlan)
        return await structured_llm.ainvoke(messages)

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
        _ = context
        done_lines = [f"- {s.thought} ({s.action}): {s.observation}" for s in completed_steps]
        prompt_parts = [
            f"【用户总体目标】\n{original_plan.goal}",
            f"【已完成步骤基线】\n{chr(10).join(done_lines) or '无'}",
            f"【异常反馈（请塑性校准，仅生成剩余未完成步骤的新 DAG）】\n{error_reason}",
        ]
        new_plan = await self._generate_plan("\n\n".join(prompt_parts), allow_tools=False)
        return new_plan.model_copy(
            update={
                "is_replan": True,
                "replan_count": original_plan.replan_count + 1,
                "plan_version": original_plan.plan_version + 1,
            }
        )
