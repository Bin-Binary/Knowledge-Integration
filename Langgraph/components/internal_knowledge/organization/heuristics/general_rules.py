# internal_knowledge/organization/heuristics/general_rules.py
import re
from typing import Optional
from components.internal_knowledge.schemas.information import Information


def heuristic_chat(info: Information) -> Optional[float]:
    """对话记录快筛：仅过滤纯标点或无实质字符的水贴"""
    text = info.information or ""
    valid_chars = len(re.findall(r"[\w\u4e00-\u9fa5]", text))
    if valid_chars / max(len(text), 1) < 0.30:
        return 0.1
    return None


def heuristic_web(info: Information) -> Optional[float]:
    """网页抓取快筛：默认交由下游评估，遇到具体噪声再扩展"""
    return None
