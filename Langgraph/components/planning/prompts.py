# components/planning/prompts.py
"""规划层提示词纯函数模板：只做字符串拼装，不持有任何状态或依赖注入。"""

from __future__ import annotations

import json
from typing import Mapping, Optional, Sequence


def build_dag_planner_system_prompt(
    *,
    structured_output: Mapping[str, object],
    workers: Mapping[str, str],
    skills: Mapping[str, str],
    tool_names: Sequence[str],
    max_probe_rounds: int,
    max_concurrency: int,
) -> str:
    """构造 DAG 规划器系统提示词（纯函数，便于单测与多入口复用）"""
    structured_output_json = json.dumps(structured_output, ensure_ascii=False)
    workers_json = json.dumps(dict(workers), ensure_ascii=False)
    skills_hint = (
        f"可用标准规程花名册（Skill Catalog）：{json.dumps(dict(skills), ensure_ascii=False)}\n"
        if skills
        else ""
    )
    tool_hint = (
        f"可用辅助工具（仅限思考与只读查阅，最多 {max_probe_rounds} 轮，支持单轮并发调用）：{list(tool_names)}。\n"
        "  - 查阅规程全貌：若目标匹配《可用标准规程花名册》，先调 `skill__read_doc(skill_name=...)` 读主入口并查看返回的子文件索引；"
        "若存在嵌套子规程或关键子契约（如 `registry.yaml`、`references/directory-contract.md`、`pipelines/ingest/submodules.md`），"
        "下一轮并发调用 `skill__read_doc(skill_name=..., doc_path=...)` 读全后再拆解步骤。\n"
        if tool_names
        else ""
    )
    return (
        "你是全局DAG任务规划专家（DAG Planner）。\n"
        f"你的任务是在**全局视角**进行任务拆解与异常重规划，直接输出结构化 {structured_output_json} 蓝图供下游并发调度。\n"
        f"可用原子执行器花名册（`assigned_node` 必须严格从中选取合法 ID）：{workers_json}\n"
        f"{skills_hint}"
        f"{tool_hint}"
        "【核心执行铁律】：\n"
        "1. **强制规程前置探测（Skill 即 SOP）**：收到用户目标后，第一时间对照《可用标准规程花名册》！只要存在匹配的规程，**严禁直接瞎猜规划**，必须在第 1 轮调用 `skill__read_doc` 读取主规程正文；若主规程内还引用了其他子规程，必须在第 2 轮继续并发调用 `skill__read_doc` 读完所有子规程，将嵌套流程**彻底扁平化展开**后再规划步骤，绝不允许把读 Skill 留给下游执行器！\n"
        "2. **先思后拆**：读完规程后，调用 `think__reflect_and_plan` 梳理独立子模块边界与依赖 DAG，再调用 `ExecutionPlan` 提交；\n"
        "3. **高并发水平拆解（严禁单个宏节点）**：底层支持同名执行器多路并行（当前并发上限 "
        f"{max_concurrency} 路）。无论是只读调研（`repo_explorer`）还是物理落盘（`workspace_builder`），"
        "只要涉及多个独立模块或流程，必须按模块边界水平拆分为多个互不依赖的并行步骤（建议最多拆为 "
        f"{max_concurrency} 路，每个落盘步骤负责 3~4 个模块），严禁把所有落盘任务塞进单个汇聚节点；\n"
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


def build_replan_user_prompt(
    *,
    goal: str,
    completed_lines: Sequence[str],
    error_reason: str,
    rag_context: Optional[str] = None,
) -> str:
    """构造重规划用户提示词（纯函数，保持原有段落顺序与措辞）"""
    prompt_parts = [
        f"【用户总体目标】\n{goal}",
        f"【已完成步骤基线】\n{chr(10).join(list(completed_lines)) or '无'}",
        f"【异常反馈（请塑性校准，仅生成剩余未完成步骤的新 DAG，注意保留最终 `workspace_builder` 落盘汇聚节点）】\n{error_reason}",
    ]
    if rag_context:
        prompt_parts.append(f"【前置知识库与规程参考】\n{rag_context}")
    return "\n\n".join(prompt_parts)


def build_plan_submit_protocol_prompt(plan_tool_name: str) -> str:
    """交卷协议提示：规程与信息收集完毕后必须通过交卷工具提交结构化计划"""
    return (
        f"\n\n【交卷协议】：规程与信息收集完毕后，请直接调用 `{plan_tool_name}` 工具提交最终的结构化执行计划。"
    )


def build_probe_exhausted_prompt(plan_tool_name: str) -> str:
    """探测轮次耗尽后的强制提交提示"""
    return (
        f"【系统提示】信息探测轮次已达上限，请立即基于已获取的规程与目录信息调用 "
        f"`{plan_tool_name}` 提交完整执行计划。"
    )


def build_linear_chain_reject_prompt(*, width: int, step_count: int, max_concurrency: int) -> str:
    """纯线性链打回提示：要求重新提交包含并行分支的 DAG"""
    return (
        f"ExecutionPlan 校验通过但并行宽度={width}（{step_count}个步骤形成纯线性链）。"
        f"底层支持 {max_concurrency} 路并行，请重新提交包含并行分支的 DAG："
        f"将独立步骤拆为共享 depends_on 的并行分支，而非 1→2→3→...→N 单链。"
        f"参考正确模式：1→2，然后 3/4/5 并行（depends_on=[2]），再 6/7 并行（depends_on=[3,4,5]）。"
    )


__all__ = [
    "build_dag_planner_system_prompt",
    "build_replan_user_prompt",
    "build_plan_submit_protocol_prompt",
    "build_probe_exhausted_prompt",
    "build_linear_chain_reject_prompt",
]