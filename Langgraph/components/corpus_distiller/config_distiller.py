"""结构化配置与错误码字典蒸馏算子：直接映射高置信度错误码与语义描述。"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

from .models import DistilledUnit

_ERR_CODE_KEYS = ("code", "error_code", "err_code", "id", "name", "type", "problem_type")
_ERR_DESC_KEYS = ("message", "msg", "description", "desc", "reason", "detail", "definition")
_PARAM_MIN_VALUE_LEN = 6
_PARAM_WEIGHT = 20.0


def _code_to_phrase(code_str: str) -> str:
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", code_str)
    return s.replace("_", " ").strip()


def _line_starts(raw_text: str) -> List[int]:
    starts = [0]
    for index, char in enumerate(raw_text):
        if char == "\n":
            starts.append(index + 1)
    return starts


def _key_line_no(raw_text: str, starts: List[int], key: str) -> int:
    """在原文中定位键名所在行（美化 JSON 下可用；单行 JSON 恒为第 1 行）"""
    needle = f'"{key}"'
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else len(raw_text)
        if needle in raw_text[start:end]:
            return index + 1
    return 1


def _line_span(raw_text: str, starts: List[int], line_no: int) -> Optional[Tuple[int, int]]:
    if line_no <= 0 or line_no > len(starts):
        return None
    start = starts[line_no - 1]
    end = starts[line_no] - 1 if line_no < len(starts) else len(raw_text)
    return (start, end)


def distill_structured_config(raw_text: str, *, info_id: str = "") -> List[DistilledUnit]:
    """递归提取配置或错误码词典中的语义定义

    两类产出：
      * 错误码 + 语义描述成对出现 -> weight=80（最高置信度）
      * 其余标量参数键值对 -> weight=20（参数即知识：阈值/策略/模式等可迭代基线）
    """
    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError:
        return []

    units: List[DistilledUnit] = []
    starts = _line_starts(raw_text)

    def _emit(text: str, weight: float, key: str) -> None:
        line_no = _key_line_no(raw_text, starts, key)
        units.append(
            DistilledUnit(
                text=text,
                weight=weight,
                source_kind="config",
                info_id=info_id,
                line_no=line_no,
                span=_line_span(raw_text, starts, line_no),
            )
        )

    def _walk(node: Any) -> None:
        if isinstance(node, dict):
            code_val = next(
                (str(node[k]).strip() for k in _ERR_CODE_KEYS if isinstance(node.get(k), str) and node[k].strip()),
                "",
            )
            desc_val = next(
                (str(node[k]).strip() for k in _ERR_DESC_KEYS if isinstance(node.get(k), str) and node[k].strip()),
                "",
            )
            if code_val and desc_val:
                code_key = next(k for k in _ERR_CODE_KEYS if str(node.get(k) or "").strip() == code_val)
                _emit(f"{_code_to_phrase(code_val)}: {desc_val}", 80.0, code_key)

            for key, value in node.items():
                if key in _ERR_CODE_KEYS or key in _ERR_DESC_KEYS:
                    continue
                if isinstance(value, (dict, list)):
                    _walk(value)
                elif isinstance(value, bool):
                    _emit(f"{_code_to_phrase(key)}: {str(value).lower()}", _PARAM_WEIGHT, key)
                elif isinstance(value, (int, float)):
                    _emit(f"{_code_to_phrase(key)}: {value}", _PARAM_WEIGHT, key)
                elif isinstance(value, str) and len(value.strip()) >= _PARAM_MIN_VALUE_LEN:
                    _emit(f"{_code_to_phrase(key)}: {value.strip()}", _PARAM_WEIGHT, key)
        elif isinstance(node, list):
            for item in node:
                _walk(item)

    _walk(payload)
    return units