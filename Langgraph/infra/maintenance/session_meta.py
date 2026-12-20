# /infra/maintenance/session_meta.py
"""会话元信息读取纯算子：Frontmatter 与 _session_meta.json 解析，零副作用可独立单测"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

import yaml

SESSION_META_FILENAME = "_session_meta.json"


def read_frontmatter(card: Path) -> Dict[str, Any]:
    """只解析首部 YAML Frontmatter，正文不载入内存"""
    try:
        with card.open("r", encoding="utf-8", errors="ignore") as fp:
            head = fp.readline()
            if head.strip() != "---":
                return {}
            lines: List[str] = []
            for line in fp:
                if line.strip() == "---":
                    break
                lines.append(line)
            return yaml.safe_load("".join(lines)) or {}
    except (OSError, yaml.YAMLError):
        return {}


def load_session_meta(session_dir: Path) -> Dict[str, Any]:
    """读取会话元信息 JSON，缺失或损坏时返回空字典"""
    meta_file = session_dir / SESSION_META_FILENAME
    if not meta_file.is_file():
        return {}
    try:
        return json.loads(meta_file.read_text(encoding="utf-8")) or {}
    except (OSError, json.JSONDecodeError):
        return {}


__all__ = ["SESSION_META_FILENAME", "load_session_meta", "read_frontmatter"]