"""源代码与构建脚本蒸馏算子：提取异常类定义、日志字面量与动作函数签名。"""
from __future__ import annotations

import ast
import re
from typing import List, Optional, Tuple

from .models import DistilledUnit

_SHELL_LOG_RE = re.compile(
    r"""(?:echo|printf|log_error|log_warn|log_info|die|fail)\s+["']([^"'$]{6,})["']"""
)
_DEF_PREFIX = "def "
_ASYNC_DEF_PREFIX = "async def "
_CLASS_PREFIX = "class "


def _identifier_to_phrase(identifier: str) -> str:
    """将驼峰或下划线标识符转为自然词组，如 ArchMismatchError -> Arch Mismatch Error"""
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", identifier)
    return s.replace("_", " ").strip()


def _line_starts(raw_code: str) -> List[int]:
    """返回每行行首的字符偏移（下标 0 对应第 1 行）"""
    starts = [0]
    for index, char in enumerate(raw_code):
        if char == "\n":
            starts.append(index + 1)
    return starts


def _abs_offset(starts: List[int], lineno: int, col_offset: int) -> Optional[int]:
    """AST 的 (lineno, col_offset) -> 原文绝对字符偏移"""
    if lineno <= 0 or lineno > len(starts) or col_offset < 0:
        return None
    return starts[lineno - 1] + col_offset


def _name_span(starts: List[int], node: ast.AST, prefix_len: int, name: str) -> Optional[Tuple[int, int]]:
    """定位定义语句中标识符在原文的逐字区间"""
    start = _abs_offset(starts, getattr(node, "lineno", 0), getattr(node, "col_offset", 0) + prefix_len)
    if start is None:
        return None
    return (start, start + len(name))


def _literal_span(starts: List[int], node: ast.AST) -> Optional[Tuple[int, int]]:
    """定位字符串字面量在原文的逐字区间（含首尾引号）"""
    start = _abs_offset(starts, getattr(node, "lineno", 0), getattr(node, "col_offset", 0))
    end = _abs_offset(starts, getattr(node, "end_lineno", 0), getattr(node, "end_col_offset", 0))
    if start is None or end is None or end <= start:
        return None
    return (start, end)


def _distill_python_ast(raw_code: str, info_id: str = "") -> List[DistilledUnit]:
    units: List[DistilledUnit] = []
    try:
        tree = ast.parse(raw_code)
    except SyntaxError:
        return units

    starts = _line_starts(raw_code)

    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            if node.name.endswith(("Error", "Exception", "Failure", "Mismatch", "Timeout")):
                phrase = _identifier_to_phrase(node.name)
                units.append(
                    DistilledUnit(
                        text=f"raise {phrase}",
                        weight=40.0,
                        source_kind="code",
                        info_id=info_id,
                        line_no=node.lineno,
                        span=_name_span(starts, node, len(_CLASS_PREFIX), node.name),
                    )
                )
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not node.name.startswith("_") and "_" in node.name:
                prefix = _ASYNC_DEF_PREFIX if isinstance(node, ast.AsyncFunctionDef) else _DEF_PREFIX
                phrase = _identifier_to_phrase(node.name)
                units.append(
                    DistilledUnit(
                        text=phrase,
                        weight=10.0,
                        source_kind="code",
                        info_id=info_id,
                        line_no=node.lineno,
                        span=_name_span(starts, node, len(prefix), node.name),
                    )
                )
        elif isinstance(node, ast.Call):
            func_name = ""
            if isinstance(node.func, ast.Attribute):
                func_name = node.func.attr.lower()
            elif isinstance(node.func, ast.Name):
                func_name = node.func.id.lower()

            if func_name in {"error", "warning", "warn", "exception", "critical", "info", "valueerror", "runtimeerror"}:
                for arg in node.args:
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and len(arg.value.strip()) >= 6:
                        units.append(
                            DistilledUnit(
                                text=arg.value.strip(),
                                weight=30.0,
                                source_kind="code",
                                info_id=info_id,
                                line_no=getattr(arg, "lineno", 0),
                                span=_literal_span(starts, arg),
                            )
                        )
                    elif isinstance(arg, ast.JoinedStr):
                        parts = [
                            v.value if isinstance(v, ast.Constant) and isinstance(v.value, str) else "<*>"
                            for v in arg.values
                        ]
                        tpl = "".join(parts).strip()
                        if len(tpl) >= 6:
                            units.append(
                                DistilledUnit(
                                    text=tpl,
                                    weight=30.0,
                                    source_kind="code",
                                    info_id=info_id,
                                    line_no=getattr(arg, "lineno", 0),
                                    span=_literal_span(starts, arg),
                                )
                            )
    return units


def distill_code_events(raw_code: str, *, suffix: str = ".py", info_id: str = "") -> List[DistilledUnit]:
    """按脚本后缀分发 Python AST 蒸馏或 Shell 日志输出蒸馏"""
    if suffix.lower() == ".py":
        return _distill_python_ast(raw_code, info_id=info_id)

    units: List[DistilledUnit] = []
    offset = 0
    for line_no, line in enumerate((raw_code or "").split("\n"), start=1):
        match = _SHELL_LOG_RE.search(line)
        if match:
            units.append(
                DistilledUnit(
                    text=match.group(1).strip(),
                    weight=25.0,
                    source_kind="code",
                    info_id=info_id,
                    line_no=line_no,
                    span=(offset + match.start(1), offset + match.end(1)),
                )
            )
        offset += len(line) + 1
    return units