# /components/internal_knowledge/storage/lex_unit_vault.py
"""链接层 I/O：lex_units/<lu>.json 读写与全量扫描（派生投影，可整体重建）。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from components.internal_knowledge.schemas.lex_unit import LexUnitDefinition
from components.internal_knowledge.storage import vault_io


def iter_lex_unit_names(lex_units_dir: Path) -> List[str]:
    """枚举链接层文件名（即词元主键），按字典序稳定排序"""
    if not lex_units_dir.is_dir():
        return []
    suffix = vault_io.LEX_UNIT_FILE_SUFFIX
    return sorted(path.name[: -len(suffix)] for path in lex_units_dir.glob(f"*{suffix}"))


def load_lex_unit(
    lex_units_dir: Path, lu_name: str
) -> Optional[LexUnitDefinition]:
    """按名水合词元；文件缺失或损坏时返回 None"""
    path = vault_io.lex_unit_path(lex_units_dir, lu_name)
    if not path.is_file():
        return None
    try:
        return LexUnitDefinition.model_validate_json(path.read_text(encoding="utf-8"))
    except ValueError:
        return None


def scan_lex_units(
    lex_units_dir: Path,
) -> Tuple[Dict[str, LexUnitDefinition], List[str]]:
    """全量扫描链接层：返回「词元主键 ➔ 定义」与文件名/主键不一致、解析失败明细"""
    units: Dict[str, LexUnitDefinition] = {}
    violations: List[str] = []
    for lu_name in iter_lex_unit_names(lex_units_dir):
        unit = load_lex_unit(lex_units_dir, lu_name)
        if unit is None:
            violations.append(f"lex_units/{lu_name}.json 不可解析或违反契约")
            continue
        if unit.name != lu_name:
            violations.append(
                f"lex_units/{lu_name}.json 主键 '{unit.name}' 与文件名不一致（违反 SSOT 绑定）"
            )
        units[lu_name] = unit
    return units, violations


def write_lex_unit(
    layout: vault_io.VaultLayout, unit: LexUnitDefinition
) -> Path:
    """原子落盘词元文件（经影子发布区中转），文件名由主键决定"""
    path = vault_io.lex_unit_path(layout.lex_units_dir, unit.name)
    text = json.dumps(unit.model_dump(mode="json"), ensure_ascii=False, indent=2)
    vault_io.write_atomic(path, text, staging_dir=layout.shadow_dir)
    return path


def delete_lex_unit(layout: vault_io.VaultLayout, lu_name: str) -> bool:
    """移除词元文件（重建/回收路径使用），返回是否真实删除"""
    path = vault_io.lex_unit_path(layout.lex_units_dir, lu_name)
    if not path.is_file():
        return False
    path.unlink()
    return True