"""结构化配置与错误码字典蒸馏算子：直接映射高置信度错误码与语义描述。"""
from __future__ import annotations

import json
import re
from typing import Any, List

from .models import DistilledUnit

_ERR_CODE_KEYS = ("code", "error_code", "err_code", "id", "name", "type", "problem_type")
_ERR_DESC_KEYS = ("message", "msg", "description", "desc", "reason", "detail", "definition")


def _code_to_phrase(code_str: str) -> str:
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", code_str)
    return s.replace("_", " ").strip()


def distill_structured_config(raw_text: str) -> List[DistilledUnit]:
    """递归提取配置或错误码词典中的高置信度语义定义（weight=80）"""
    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError:
        return []

    units: List[DistilledUnit] = []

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
                units.append(
                    DistilledUnit(
                        text=f"{_code_to_phrase(code_val)}: {desc_val}",
                        weight=80,
                        source_kind="config",
                    )
                )
            for v in node.values():
                if isinstance(v, (dict, list)):
                    _walk(v)
        elif isinstance(node, list):
            for item in node:
                _walk(item)

    _walk(payload)
    return units
