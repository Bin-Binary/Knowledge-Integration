# components/planning/strategies/dag_planner.py
from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional, Sequence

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
    """纯粹的 PlannerProtocol 策略实现：支持前置扁平展开 Skill SOP 与轻量思考，最终强约束输出 ExecutionPlan"""

    def __init__(
        self,
        *,
        llm_client: Any,
        available_workers: Dict[str, str],
        available_skills: Optional[Dict[str, str]] = None,
        tools: Sequence[BaseTool] = (),
        max_probe_rounds: int = 3,
    ) -> None:
        if not available_workers:
            raise ValueError("CyberneticDagPlanner 初始化失败：available_workers 不能为空。")
        self._llm = llm_client
        self._workers = dict(available_workers)
        self._skills = dict(available_skills) if available_skills else {}
        self._tools = list(tools)
        self._structured_output = ExecutionPlan.to_prompt_guide()
        self._max_probe_rounds = max(0, min(max_probe_rounds, 4))
        self._max_concurrency: int = 4

    @staticmethod
    def _compute_parallel_width(plan: ExecutionPlan) -> int:
        """计算 DAG 的最大并行宽度（同一深度层最多可并行执行的步骤数）。宽度=1 表示纯线性链。"""
        if not plan.steps:
            return 0
        depth_map: Dict[int, int] = {}
        for step in sorted(plan.steps, key=lambda s: s.step_id):
            if not step.depends_on:
                depth_map[step.step_id] = 0
            else:
                deps = [depth_map[d] for d in step.depends_on if d in depth_map]
                depth_map[step.step_id] = (max(deps) + 1) if deps else 0
        layer_counts: Dict[int, int] = {}
        for depth in depth_map.values():
            layer_counts[depth] = layer_counts.get(depth, 0) + 1
        return max(layer_counts.values()) if layer_counts else 1

    def apply_budget(self, *, max_rounds: int, max_concurrency: Optional[int] = None) -> None:
        """相位 1 粗键预算：收紧探测轮次上界并同步并发槽位容量（D14）"""
        self._max_probe_rounds = max(0, min(self._max_probe_rounds, int(max_rounds), 4))
        if max_concurrency is not None:
            self._max_concurrency = max(1, int(max_concurrency))

    def _build_system_prompt(self, *, active_tools: Sequence[BaseTool]) -> str:
        structured_output = json.dumps(self._structured_output, ensure_ascii=False)
        workers_json = json.dumps(self._workers, ensure_ascii=False)
        skills_hint = (
            f"可用标准规程花名册（Skill Catalog）：{json.dumps(self._skills, ensure_ascii=False)}\n"
            if self._skills
            else ""
        )
        tool_hint = (
            f"可用辅助工具（仅限思考与只读查阅，最多 {self._max_probe_rounds} 轮，支持单轮并发调用）：{[t.name for t in active_tools]}。\n"
            "  - 查阅规程全貌：若目标匹配《可用标准规程花名册》，先调 `skill__read_doc(skill_name=...)` 读主入口并查看返回的子文件索引；"
            "若存在嵌套子规程或关键子契约（如 `registry.yaml`、`references/directory-contract.md`、`pipelines/ingest/submodules.md`），"
            "下一轮并发调用 `skill__read_doc(skill_name=..., doc_path=...)` 读全后再拆解步骤。\n"
            if active_tools
            else ""
        )
        return (
            "你是全局DAG任务规划专家（DAG Planner）。\n"
            f"你的任务是在**全局视角**进行任务拆解与异常重规划，直接输出结构化 {structured_output} 蓝图供下游并发调度。\n"
            f"可用原子执行器花名册（`assigned_node` 必须严格从中选取合法 ID）：{workers_json}\n"
            f"{skills_hint}"
            f"{tool_hint}"
            "【核心执行铁律】：\n"
            "1. **强制规程前置探测（Skill 即 SOP）**：收到用户目标后，第一时间对照《可用标准规程花名册》！只要存在匹配的规程，**严禁直接瞎猜规划**，必须在第 1 轮调用 `skill__read_doc` 读取主规程正文；若主规程内还引用了其他子规程，必须在第 2 轮继续并发调用 `skill__read_doc` 读完所有子规程，将嵌套流程**彻底扁平化展开**后再规划步骤，绝不允许把读 Skill 留给下游执行器！\n"
            "2. **先思后拆**：读完规程后，调用 `think__reflect_and_plan` 梳理独立子模块边界与依赖 DAG，再调用 `ExecutionPlan` 提交；\n"
            "3. **高并发水平拆解（严禁单个宏节点）**：底层支持同名执行器多路并行（当前并发上限 "
            f"{self._max_concurrency} 路）。无论是只读调研（`repo_explorer`）还是物理落盘（`workspace_builder`），"
            "只要涉及多个独立模块或流程，必须按模块边界水平拆分为多个互不依赖的并行步骤（建议最多拆为 "
            f"{self._max_concurrency} 路，每个落盘步骤负责 3~4 个模块），严禁把所有落盘任务塞进单个汇聚节点；\n"
            "  **并行拆解检查清单**（提交前必须逐条自检）：\n"
            "  - 是否有 3 个以上步骤形成单链 A→B→C→D？若有，必须检查中间能否拆出并行分支；\n"
            "  - 多个独立模块的写盘步骤是否共享同一 depends_on？若不共享则被强制串行，必须改为共享前置以并行；\n"
            "  - 纯调研步骤与写盘步骤是否无数据依赖却串行排布？若无依赖则应并行；\n"
            "  - SOP/规程中的线性阶段序列不等于 DAG 必须线性——凡是阶段间无数据依赖的，必须在 DAG 中拆为并行分支；\n"
            "  ❌ **反模式（将被拒绝）**：1→2→3→4→5→6→7→8→9→10→11（纯线性链，每步 depends_on=[前一步]，并行宽度=1）\n"
            "  ✅ **正确模式**：1→2，然后 3/4/5 并行（共享 depends_on=[2]），再 6/7 并行（depends_on=[3,4,5]），8 汇总（depends_on=[6,7]）\n"
            "4. **落盘闭环完整性**：凡是要求生成/构建/更新代码、配置或知识库文档的目标，必须在调研步骤之后规划对应的 "
            "`workspace_builder` 并行落盘步骤执行物理落盘，严禁只规划只读步骤就结束（仅在需要生成全局总览索引时，才在最后加 1 个轻量汇总步骤）；\n"
            "5. **零重复调研**：每个只读步骤负责明确的独立模块边界，一次性核验准确并写入工作记忆，严禁规划“初探”+“复核”两轮重复全量扫描。"
        )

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
            SystemMessage(
                content=sys_prompt
                + f"\n\n【交卷协议】：规程与信息收集完毕后，请直接调用 `{plan_tool_name}` 工具提交最终的结构化执行计划。"
            ),
            HumanMessage(content=user_prompt + skill_nudge),
        ]

        # 探测轮次 + 2 轮强制交卷/自愈缓冲轮次
        total_turns = probe_rounds + 2
        for turn in range(1, total_turns + 1):
            is_force_submit = turn > probe_rounds
            if is_force_submit and turn == probe_rounds + 1:
                messages.append(
                    HumanMessage(
                        content=f"【系统提示】信息探测轮次已达上限，请立即基于已获取的规程与目录信息调用 `{plan_tool_name}` 提交完整执行计划。"
                    )
                )

            bound_llm = (
                raw_model.bind_tools([ExecutionPlan], tool_choice="required")
                if is_force_submit
                else raw_model.bind_tools(all_tools)
            )

            ai_msg = await bound_llm.ainvoke(messages)
            tool_calls = getattr(ai_msg, "tool_calls", None) or []

            if not tool_calls:
                logger.warning("[CyberneticDagPlanner] Turn #%d 未触发工具调用，转入结构化输出兜底", turn)
                method = getattr(self._llm, "method", None)
                build_kw = {"method": method} if method is not None else {}
                return await raw_model.with_structured_output(ExecutionPlan, **build_kw).ainvoke(
                    [*messages, ai_msg, HumanMessage(content=f"请立即输出合法的 {plan_tool_name} JSON。")]
                )

            logger.info(
                "[CyberneticDagPlanner] Turn #%d 调用工具: %s",
                turn,
                [tc.get("name") for tc in tool_calls],
            )
            messages.append(ai_msg)

            # 1. 先执行本轮所有普通探针工具
            plan_calls = []
            for idx, tc in enumerate(tool_calls):
                t_name = tc.get("name", "")
                tc_id = tc.get("id") or f"tc_{turn}_{idx}_{t_name}"
                if t_name == plan_tool_name:
                    plan_calls.append((tc_id, tc.get("args") or {}))
                    continue

                tool_obj = tool_map.get(t_name)
                if tool_obj is not None:
                    try:
                        obs = (
                            await tool_obj.ainvoke(tc.get("args") or {})
                            if getattr(tool_obj, "coroutine", None) is not None
                            else tool_obj.invoke(tc.get("args") or {})
                        )
                    except Exception as exc:
                        obs = f"Tool '{t_name}' execution failed: {exc}"
                else:
                    obs = f"Tool '{t_name}' not available"
                messages.append(ToolMessage(content=str(obs)[:8000], tool_call_id=tc_id, name=t_name))

            # 2. 再校验交卷工具 ExecutionPlan，失败时记录详细日志并喂回模型自愈修正
            for tc_id, t_args in plan_calls:
                try:
                    plan = ExecutionPlan.model_validate(t_args)
                    width = self._compute_parallel_width(plan)
                    if width <= 1 and len(plan.steps) > 3 and turn < total_turns:
                        logger.warning(
                            "[CyberneticDagPlanner] Turn #%d 计划并行宽度=%d（%d步骤线性链），要求重新规划",
                            turn, width, len(plan.steps),
                        )
                        messages.append(ToolMessage(
                            content=(
                                f"ExecutionPlan 校验通过但并行宽度={width}（{len(plan.steps)}个步骤形成纯线性链）。"
                                f"底层支持 {self._max_concurrency} 路并行，请重新提交包含并行分支的 DAG："
                                f"将独立步骤拆为共享 depends_on 的并行分支，而非 1→2→3→...→N 单链。"
                                f"参考正确模式：1→2，然后 3/4/5 并行（depends_on=[2]），再 6/7 并行（depends_on=[3,4,5]）。"
                            ),
                            tool_call_id=tc_id,
                            name=plan_tool_name,
                        ))
                        continue
                    if width <= 1 and len(plan.steps) > 3:
                        logger.warning(
                            "[CyberneticDagPlanner] Turn #%d 线性链计划被接受（已达最大轮次）width=%d steps=%d",
                            turn, width, len(plan.steps),
                        )
                    else:
                        logger.info(
                            "[CyberneticDagPlanner] Turn #%d 计划并行宽度=%d steps=%d",
                            turn, width, len(plan.steps),
                        )
                    return plan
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
        prompt_parts = [
            f"【用户总体目标】\n{original_plan.goal}",
            f"【已完成步骤基线】\n{chr(10).join(done_lines) or '无'}",
            f"【异常反馈（请塑性校准，仅生成剩余未完成步骤的新 DAG，注意保留最终 `workspace_builder` 落盘汇聚节点）】\n{error_reason}",
        ]
        if context.rag_context:
            prompt_parts.append(f"【前置知识库与规程参考】\n{context.rag_context}")
        new_plan = await self._generate_plan("\n\n".join(prompt_parts), allow_tools=False)
        return new_plan.model_copy(
            update={
                "is_replan": True,
                "replan_count": original_plan.replan_count + 1,
                "plan_version": original_plan.plan_version + 1,
            }
        )
