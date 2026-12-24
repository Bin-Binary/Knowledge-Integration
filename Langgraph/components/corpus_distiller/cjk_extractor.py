"""中文及中英混合语义候选词元提取器（零重型模型依赖，基于高精技术词法模式）。"""
from __future__ import annotations

import re
from typing import List, Tuple

# 过滤无独立框架语义的中文轻动词
CJK_STOP_VERBS = {"进行", "执行", "发生", "出现", "触发", "开始", "完成", "使用", "通过"}

# 匹配 "动作+状态结果" 或 "名词+异常状态"（如：架构错配、校验失败、连接超时、依赖缺失）
_CJK_EVENT_RE = re.compile(
    r"([\u4e00-\u9fa5]{2,6})(失败|错误|异常|超时|错配|缺失|中断|拒绝|冲突|崩溃)"
)

# 匹配纯中文核心动作词（排除停用轻动词后，如：重编译、回滚、挂载、解压缩）
_CJK_ACTION_RE = re.compile(
    r"(?:正在|无法|未能|禁止|自动|手动)([\u4e00-\u9fa5]{2,4})"
)


def extract_cjk_lus(text: str) -> List[Tuple[str, str]]:
    """提取中文事件词元，返回 [(lu_name, category), ...]"""
    results: List[Tuple[str, str]] = []
    seen = set()

    # 1. 提取带状态后缀的事件词
    for match in _CJK_EVENT_RE.finditer(text):
        stem, suffix_word = match.group(1), match.group(2)
        if stem in CJK_STOP_VERBS:
            continue
        full_term = f"{stem}{suffix_word}"
        pos_tag = ".n" if suffix_word in {"错误", "异常", "错配", "冲突"} else ".v"
        lu_name = f"{full_term}{pos_tag}"
        if lu_name not in seen:
            seen.add(lu_name)
            results.append((lu_name, "CJK_Event_Term"))

    # 2. 提取情态/体貌词引导的纯中文动作
    for match in _CJK_ACTION_RE.finditer(text):
        verb = match.group(1)
        if verb not in CJK_STOP_VERBS and len(verb) >= 2:
            lu_name = f"{verb}.v"
            if lu_name not in seen:
                seen.add(lu_name)
                results.append((lu_name, "CJK_Action_Verb"))

    return results
