# /components/planning/llm_planner.py
import json
import logging
from typing import Dict, List, Optional

from protocols import PlannerProtocol, StructuredLLMProtocol
from protocols.integration import SkillCatalogProtocol
from schemas import (
    RouteContext,
    AgentStep,
    ExecutionPlan,
)
from infra import log_execution, emit_component_status

logger = logging.getLogger(__name__)

SKILL_HINT_PREFIX = "skill:"


class LLMPlanner(PlannerProtocol):
    """
    基于结构化大模型的任务规划器（实现 PlannerProtocol）：
    1. create_plan: 将复杂目标拆解为带 DAG 依赖关系的原子执行步骤；
    2. replan: 当某一步骤执行失败时，保留已完成步骤的成果，动态调整剩余执行路径。

    两阶段技能加载（Progressive Disclosure）：
    - 规划期仅注入可用技能的轻量元数据（name + description + 授权节点），由 LLM 语义匹配并在 tool_hints 中声明；
    - 完整 SKILL.md 规程延迟至下游执行期懒加载，保持规划器纯净与轻量。
    """

    def __init__(
        self,
        llm_client: StructuredLLMProtocol,
        available_executors: Dict[str, str],
        default_executor: Optional[str] = None,
        skill_catalog: Optional[SkillCatalogProtocol] = None,
    ) -> None:
        if not available_executors:
            raise ValueError("LLMPlanner 初始化失败：available_executors 不能为空。")
        self._llm = llm_client
        self._available_executors = available_executors
        self._default_executor = (
            default_executor
            if default_executor in available_executors
            else next(iter(available_executors))
        )
        self._skill_catalog = skill_catalog
        self._schema_plan_guide = ExecutionPlan.to_prompt_guide()

    def _format_executor_catalog(self) -> str:
        return "\n".join(
            f"- `{node_id}`: {desc}" for node_id, desc in self._available_executors.items()
        )

    def _format_skill_catalog(self) -> str:
        """聚合所有可规划原子执行器的可用技能元数据（仅暴露 name + description + 授权节点）"""
        if self._skill_catalog is None:
            return "无可用外部技能"

        skill_nodes_map: Dict[str, List[str]] = {}
        skill_desc_map: Dict[str, str] = {}

        for node_id in self._available_executors:
            for meta in self._skill_catalog.list_skills_for_agent(node_id):
                skill_desc_map[meta.name] = meta.description
                skill_nodes_map.setdefault(meta.name, []).append(node_id)

        if not skill_desc_map:
            return "无可用外部技能"

        lines: List[str] = []
        for skill_name, desc in skill_desc_map.items():
            allowed_nodes = ", ".join(f"`{n}`" for n in skill_nodes_map[skill_name])
            lines.append(f"- `{skill_name}` (授权节点: {allowed_nodes}): {desc}")
        return "\n".join(lines)

    def _sanitize_plan_nodes(self, plan: ExecutionPlan) -> ExecutionPlan:
        """防御性校验：若模型输出了未注册的 assigned_node，自动收敛至 default_executor"""
        sanitized_steps = []
        changed = False
        for step in plan.steps:
            if step.assigned_node not in self._available_executors:
                logger.warning(
                    "[LLMPlanner] Step %d assigned unknown node '%s', falling back to '%s'",
                    step.step_id,
                    step.assigned_node,
                    self._default_executor,
                )
                sanitized_steps.append(
                    step.model_copy(update={"assigned_node": self._default_executor})
                )
                changed = True
            else:
                sanitized_steps.append(step)

        return plan.model_copy(update={"steps": sanitized_steps}) if changed else plan

    def _build_plan_step_prompt(self) -> str:
        return (
            "【DAG节点规则】\n"
            f"1. Skill即SOP: 若任务语义匹配某个Skill，按该Skill的标准流程拆解步骤，在 `tool_hints` 中填入 `\"{SKILL_HINT_PREFIX}<技能标识>\"` 并将 `assigned_node` 指向对应授权节点；\n"
            "2. 依赖精准：无前置依赖的步骤 `depends_on` 设为空列表 `[]`；需要前序结果的步骤必须填写对应的 `step_id`；\n"
            "3. 信息透传：在 `expected_output` 中明确写出该步骤应输出的关键信息，方便下游步骤消费。"
        )

    @staticmethod
    def _format_plan_status(plan: ExecutionPlan, prefix: str = "执行计划已生成") -> str:
        """将 ExecutionPlan 格式化为前端可读的结构化状态文本"""
        header = f"📋 **{prefix}**（目标：{plan.goal}，共 {len(plan.steps)} 步）"
        step_lines: List[str] = [header]
        for s in plan.steps:
            dep_tag = f" [依赖: {', '.join(map(str, s.depends_on))}]" if s.depends_on else ""
            skill_tag = f" ({', '.join(s.tool_hints)})" if s.tool_hints else ""
            step_lines.append(
                f"  - 步骤 {s.step_id} `{s.assigned_node}`{dep_tag}{skill_tag}: {s.description}"
            )
        return "\n".join(step_lines) + "\n"

    @log_execution("LLMPlanner.create_plan")
    async def create_plan(self, context: RouteContext) -> ExecutionPlan:
        sys_prompt = (
            "你是企业级智能体系统的任务规划专家（Task Planner）。\n"
            "你的职责是将用户的复杂需求拆解为清晰、可独立执行的 DAG 有向无环图。\n\n"
            "【可用的原子执行器列表】\n"
            f"{self._format_executor_catalog()}\n\n"
            "【可用的Skill列表】\n"
            f"{self._format_skill_catalog()}\n\n"
            f"【输出数据结构规范】\n{self._schema_plan_guide}\n\n"
            "【规划规则】\n"
            "1. 颗粒度适中：每个步骤只聚焦一个明确的子目标，避免过度碎片化。\n"
            "2. 首次规划时 `is_replan` 必须为 `false`，`replan_count` 为 `0`。"
        )

        plan_step_prompt = self._build_plan_step_prompt()
        sys_prompt = f"{sys_prompt}\n\n{plan_step_prompt}"

        user_parts = [f"【用户当前目标】\n{context.current_input}"]
        safe_history = [
            m.model_dump(include={"role", "content"}) for m in context.safe_history[-6:]
        ]
        if safe_history:
            user_parts.append(f"【近期对话历史】\n{json.dumps(safe_history, ensure_ascii=False)}")
        if context.rag_context:
            user_parts.append(f"【内部知识库已有背景资料】\n{context.rag_context}")

        messages = [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": "\n\n".join(user_parts)},
        ]

        emit_component_status("🧠 正在分析任务并制定执行计划...\n")
        raw_plan = await self._llm.generate_structured(messages, ExecutionPlan)
        plan = self._sanitize_plan_nodes(raw_plan)
        emit_component_status(self._format_plan_status(plan, prefix="执行计划已生成"))
        return plan

    @log_execution("LLMPlanner.replan")
    async def replan(
        self,
        context: RouteContext,
        original_plan: ExecutionPlan,
        completed_steps: List[AgentStep],
        error_reason: str,
    ) -> ExecutionPlan:
        next_replan_count = original_plan.replan_count + 1

        completed_summary = [
            {
                "step_index": s.step_index,
                "task": s.thought,
                "action": s.action,
                "observation": s.observation,
            }
            for s in completed_steps
        ]

        sys_prompt = (
            "你是一个企业级智能体系统的动态重规划专家（Dynamic Replanner）。\n"
            "原计划在执行过程中遭遇了异常或阻塞，请结合【已完成步骤的成果】与【失败原因】，重新制定后续执行计划。\n\n"
            "【可用的原子执行器列表】\n"
            f"{self._format_executor_catalog()}\n\n"
            "【可用的Skill列表】\n"
            f"{self._format_skill_catalog()}\n\n"
            f"【输出数据结构规范】\n{self._schema_plan_guide}\n\n"
            "【重规划约束】\n"
            "1. 严禁重复规划已经成功完成的步骤，请直接基于已有成果规划剩余必要步骤（若已有信息已足够回答用户，可仅规划 1 个汇总步骤）。\n"
            "2. 针对失败原因调整策略（如更换执行器、简化查询条件或采用降级路径）。\n"
            f"3. 输出中 `is_replan` 必须为 `true`，`replan_count` 必须设为 `{next_replan_count}`。"
        )

        plan_step_prompt = self._build_plan_step_prompt()
        sys_prompt = f"{sys_prompt}\n\n{plan_step_prompt}"

        user_content = (
            f"【原始任务目标】\n{original_plan.goal}\n\n"
            f"【原计划步骤】\n{original_plan.model_dump_json(indent=2)}\n\n"
            f"【已成功完成的步骤及观察结果】\n{json.dumps(completed_summary, ensure_ascii=False, indent=2)}\n\n"
            f"【本次执行失败原因】\n{error_reason}"
        )

        messages = [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": user_content},
        ]

        emit_component_status(f"🔄 正在触发第 {next_replan_count} 次动态重规划...\n")
        raw_replan = await self._llm.generate_structured(messages, ExecutionPlan)
        plan = self._sanitize_plan_nodes(raw_replan).model_copy(
            update={"is_replan": True, "replan_count": next_replan_count}
        )
        emit_component_status(
            self._format_plan_status(plan, prefix=f"第 {next_replan_count} 次重规划已就绪")
        )
        return plan
