"""结构化配置纯内存切片算子（零 I/O 依赖，支持文件 Handler 与直通投料复用）。"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Tuple

from components.internal_knowledge.acquisition.direct_source import (
    DEFAULT_CHUNK_CHARS,
    TextBlock,
    split_text_blocks,
)

# 规则项中常见的高辨识度语义标识字段，用于生成稳定可读的确定性锚点
_IDENTITY_KEYS = ("name", "id", "problem_type", "rule_id", "type", "key", "title")


def _extract_item_label(item: Any) -> str:
    """从单个规则对象中提取稳定语义标签，增强锚点可读性与跨版本稳定性"""
    if not isinstance(item, dict):
        return ""
    for key in _IDENTITY_KEYS:
        val = item.get(key)
        if isinstance(val, str) and val.strip():
            safe = "".join(c if c.isalnum() or c in ("_", "-") else "_" for c in val.strip())
            return f":{safe[:48]}"
    return ""


def _slice_json_payload(
    payload: Any, fallback_text: str, fallback_chunk_chars: int
) -> List[TextBlock]:
    """将解析后的 JSON 结构按原子语义对象拆分为确定性 TextBlock 列表"""
    blocks: List[TextBlock] = []

    if isinstance(payload, dict):
        header_meta: Dict[str, Any] = {}
        list_sections: List[Tuple[str, List[Any]]] = []
        dict_sections: List[Tuple[str, Dict[str, Any]]] = []

        for k, v in payload.items():
            if isinstance(v, list):
                list_sections.append((k, v))
            elif isinstance(v, dict):
                dict_sections.append((k, v))
            else:
                header_meta[k] = v

        # 1. 列表型规则集合：
        #    - 若元素全为标量（如字符串词表），整体聚合为 1 个词表块，避免单个单词碎裂成几十条切片
        #    - 若元素为字典/嵌套对象（如 patterns），每个元素独立成块
        for section_key, items in list_sections:
            if not items:
                continue
            if all(not isinstance(x, (dict, list)) for x in items):
                chunk_obj: Dict[str, Any] = {}
                if header_meta:
                    chunk_obj["_context"] = header_meta
                chunk_obj[section_key] = items
                blocks.append(
                    TextBlock(
                        anchor=f"json={section_key}",
                        text=json.dumps(chunk_obj, ensure_ascii=False, indent=2),
                    )
                )
                continue

            for idx, item in enumerate(items):
                label = _extract_item_label(item)
                anchor = f"json={section_key}[{idx}]{label}"
                chunk_obj = {}
                if header_meta:
                    chunk_obj["_context"] = header_meta
                chunk_obj[section_key] = item
                blocks.append(
                    TextBlock(
                        anchor=anchor,
                        text=json.dumps(chunk_obj, ensure_ascii=False, indent=2),
                    )
                )

        # 2. 嵌套字典型配置节：每个子字典独立成块
        for section_key, sub_dict in dict_sections:
            anchor = f"json={section_key}"
            chunk_obj = (
                {"_context": header_meta, section_key: sub_dict}
                if header_meta
                else {section_key: sub_dict}
            )
            blocks.append(
                TextBlock(
                    anchor=anchor,
                    text=json.dumps(chunk_obj, ensure_ascii=False, indent=2),
                )
            )

        # 3. 纯扁平 KV 字典（无任何嵌套 list/dict）：整体作为一个完整原子块
        if not blocks and header_meta:
            blocks.append(
                TextBlock(
                    anchor="json=root",
                    text=json.dumps(header_meta, ensure_ascii=False, indent=2),
                )
            )

    elif isinstance(payload, list):
        for idx, item in enumerate(payload):
            label = _extract_item_label(item)
            blocks.append(
                TextBlock(
                    anchor=f"json=[{idx}]{label}",
                    text=json.dumps(item, ensure_ascii=False, indent=2),
                )
            )

    return blocks or split_text_blocks(fallback_text, chunk_chars=fallback_chunk_chars)


def slice_json_text(
    raw_text: str,
    *,
    fallback_chunk_chars: int = DEFAULT_CHUNK_CHARS,
) -> List[TextBlock]:
    """纯函数入口：将 JSON 字符串按语义对象原子切片，非标准 JSON 自动优雅降级为文本切块"""
    cleaned = (raw_text or "").strip()
    if not cleaned:
        return []
    try:
        payload = json.loads(cleaned)
        return _slice_json_payload(payload, cleaned, fallback_chunk_chars)
    except json.JSONDecodeError:
        return split_text_blocks(cleaned, chunk_chars=fallback_chunk_chars)
