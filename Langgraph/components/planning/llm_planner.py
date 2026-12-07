# /components/planning/llm_planner.py
import json
import logging
from typing import Any, Dict, List, Optional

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
        # [新增] 规划期优化开关：开启后在 _sanitize_plan_nodes 中收敛重复的汇总型步骤
        collapse_redundant_steps: bool = True,
    ) -> None:
        if not available_executors:
            raise ValueError("LLMPlanner 初始化失败：available_executors 不能为空。")
        self._llm = llm_client
        # [新增] 记录收敛开关，供 _sanitize_plan_nodes 判定是否执行步骤裁剪
        self._collapse_redundant_steps = collapse_redundant_steps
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

    # [新增] 规划期优化：确定性收敛同一汇总型执行器的重复步骤，不依赖 LLM 是否遵守提示词
    def _collapse_redundant_summarizer_steps(
        self, steps: List[Any]
    ) -> List[Any]:
        """确定性收敛：汇总型执行器在计划中至多保留一个步骤（取最后一个），
        被删除步骤的前置依赖平移到保留步骤上，避免"先分析再汇总"造成两次重复的长文本生成。"""
        # [新增] 仅当同一执行器被排入 ≥2 步时才触发裁剪；1 步计划原样返回
        summarizer_steps = [s for s in steps if s.assigned_node == self._default_executor]
        if len(summarizer_steps) <= 1:
            return steps

        keep_step = summarizer_steps[-1]
        removed_ids = {s.step_id for s in summarizer_steps if s.step_id != keep_step.step_id}
        inherited_deps: List[int] = []
        for removed in summarizer_steps:
            if removed.step_id in removed_ids:
                for dep in removed.depends_on:
                    if dep not in removed_ids and dep not in inherited_deps:
                        inherited_deps.append(dep)

        collapsed: List[Any] = []
        for step in steps:
            if step.step_id in removed_ids:
                continue
            if step.step_id == keep_step.step_id:
                deps = [d for d in step.depends_on if d not in removed_ids]
                for dep in inherited_deps:
                    if dep not in deps:
                        deps.append(dep)
                step = step.model_copy(update={"depends_on": deps})
            elif any(dep in removed_ids for dep in step.depends_on):
                step = step.model_copy(
                    update={
                        "depends_on": [d for d in step.depends_on if d not in removed_ids]
                    }
                )
            collapsed.append(step)

        logger.info(
            "[LLMPlanner] 已收敛冗余汇总步骤 %s，保留末步 %d",
            sorted(removed_ids),
            keep_step.step_id,
        )
        return collapsed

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

        # [新增] 节点归属校验后执行步骤收敛，开关关闭时保持原始计划不变
        collapsed = (
            self._collapse_redundant_summarizer_steps(sanitized_steps)
            if self._collapse_redundant_steps
            else sanitized_steps
        )
        if len(collapsed) != len(sanitized_steps):
            changed = True

        return plan.model_copy(update={"steps": collapsed}) if changed else plan

    def _build_plan_step_prompt(self) -> str:
        return (
            "【DAG节点规则】\n"
            f"1. Skill即SOP: 若任务语义匹配某个Skill，按该Skill的标准流程拆解步骤，在 `tool_hints` 中填入 `\"{SKILL_HINT_PREFIX}<技能标识>\"` 并将 `assigned_node` 指向对应授权节点；\n"
            "2. 依赖精准：无前置依赖的步骤 `depends_on` 设为空列表 `[]`；需要前序结果的步骤必须填写对应的 `step_id`；\n"
            "3. 信息透传：在 `expected_output` 中明确写出该步骤应输出的关键信息，方便下游步骤消费；\n"
            "4. 同器合并与并行拆解：同一 `assigned_node` 对同一目标的连续探索动作（如先列目录再读文件）必须合并为一个步骤；"
            "仅当存在多个完全独立的并行目标（如同时处理多个独立仓库）时，才拆分为 `depends_on: []` 的并行步骤。\n"
            "5. 终态直出：若最终需要向用户输出完整答复，应由末步的汇总型执行器（如 general_chat_agent）直接产出终版答案，"
            "其 `expected_output` 需明确要求\"输出面向用户的完整最终答复\"；严禁在末步之后追加额外的汇总/整理步骤，"
            "也严禁在其之前再插入一个同类型但不产出最终答复的纯分析步骤（分析与总结应合并进同一步）。"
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
