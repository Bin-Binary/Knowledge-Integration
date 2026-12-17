# /infra/deepagent/middlewares/prompts.py
"""中间件提示词纯文本模板：只做字符串拼装，不持有任何状态或依赖注入。"""

from __future__ import annotations

TRUNCATION_NUDGE_PROMPT = (
    "[SYSTEM] 上一轮输出因长度上限被截断，请精简单次参数后继续调用工具完成剩余动作。"
    "单轮累计写入请控制在 16KB（约 1~2 个文件）以内，超长文件请先写骨架再用 `edit_file` 分段追加。"
)


def build_hard_stop_prompt(current_round: int, max_rounds: int) -> str:
    """最后一轮硬熔断：禁用工具前的结构化进度交接指令"""
    return (
        f"[SYSTEM HARD STOP] 你已到达最后一轮（第 {current_round}/{max_rounds} 轮），所有工具已禁用。"
        "系统即将强制中断当前会话并开启下一棒干净上下文接力！"
        "请立即输出结构化进度交接清单（明确列出：1.已落盘文件路径或MemoryRef；2.尚未完成的剩余任务），"
        "严禁编造已完成声明。"
    )


def build_offload_nudge_prompt(current_round: int, max_rounds: int) -> str:
    """倒数第二轮收口提醒：A 收卷归档 / B 主动止损接力 二选一"""
    return (
        f"[SYSTEM CHECKPOINT] 这是倒数第 2 轮（第 {current_round}/{max_rounds} 轮），下一轮将禁用所有工具并退场！"
        "严禁继续扫描探索！已读取过的文件（含源码、skill 定义、registry.yaml、references 等）"
        "严禁重复读取，请用 `memory__read_refs` 取已缓存结论。\n"
        "请根据当前剩余工作量二选一收口：\n"
        "【情况 A：剩余文件/动作本轮能全部写完】\n"
        "  1. 立即调用 `write_file` 完成落盘，并通过内置 `ls` 或 `glob` 确认目标文件已生成；\n"
        "  2. 立即调用 `cybernetics__culminate_process(trigger='TARGET_ACHIEVED', "
        "imprint_legacy={'verified_files': [...], 'key_findings': ...})`，"
        "声明目标已达成，触发系统收卷归档，无需等待下一轮硬熔断！\n"
        "【情况 B：任务过于庞大，本轮绝对写不完】\n"
        "  1. 若本轮已写入部分文件，先调用内置 `ls` / `glob` 核实实际已落盘文件清单（严禁凭记忆编造）；\n"
        "  2. 立即调用 `cybernetics__culminate_process(trigger='TEMPORAL_TIMEOUT', "
        "imprint_legacy={'verified_files': [...], 'remaining_todos': [...], 'key_findings': ...})`，"
        "触发系统自动开启下一棒全新上下文接力完成剩余工作！"
    )
