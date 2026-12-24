"""源代码与构建脚本蒸馏算子：提取异常类定义、日志字面量与动作函数签名。"""
from __future__ import annotations

import ast
import re
from typing import List

from .models import DistilledUnit

_SHELL_LOG_RE = re.compile(
    r"""(?:echo|printf|log_error|log_warn|log_info|die|fail)\s+["']([^"'$]{6,})["']"""
)


def _identifier_to_phrase(identifier: str) -> str:
    """将驼峰或下划线标识符转为自然词组，如 ArchMismatchError -> Arch Mismatch Error"""
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", identifier)
    return s.replace("_", " ").strip()


def _distill_python_ast(raw_code: str) -> List[DistilledUnit]:
    units: List[DistilledUnit] = []
    try:
        tree = ast.parse(raw_code)
    except SyntaxError:
        return units

    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            if node.name.endswith(("Error", "Exception", "Failure", "Mismatch", "Timeout")):
                phrase = _identifier_to_phrase(node.name)
                units.append(DistilledUnit(text=f"raise {phrase}", weight=40, source_kind="code"))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not node.name.startswith("_") and "_" in node.name:
                phrase = _identifier_to_phrase(node.name)
                units.append(DistilledUnit(text=phrase, weight=10, source_kind="code"))
        elif isinstance(node, ast.Call):
            func_name = ""
            if isinstance(node.func, ast.Attribute):
                func_name = node.func.attr.lower()
            elif isinstance(node.func, ast.Name):
                func_name = node.func.id.lower()

            if func_name in {"error", "warning", "warn", "exception", "critical", "info", "valueerror", "runtimeerror"}:
                for arg in node.args:
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and len(arg.value.strip()) >= 6:
                        units.append(DistilledUnit(text=arg.value.strip(), weight=30, source_kind="code"))
                    elif isinstance(arg, ast.JoinedStr):
                        parts = [
                            v.value if isinstance(v, ast.Constant) and isinstance(v.value, str) else "<*>"
                            for v in arg.values
                        ]
                        tpl = "".join(parts).strip()
                        if len(tpl) >= 6:
                            units.append(DistilledUnit(text=tpl, weight=30, source_kind="code"))
    return units


def distill_code_events(raw_code: str, *, suffix: str = ".py") -> List[DistilledUnit]:
    """按脚本后缀分发 Python AST 蒸馏或 Shell 日志输出蒸馏"""
    if suffix.lower() == ".py":
        return _distill_python_ast(raw_code)

    units: List[DistilledUnit] = []
    for line in (raw_code or "").splitlines():
        match = _SHELL_LOG_RE.search(line)
        if match:
            units.append(DistilledUnit(text=match.group(1).strip(), weight=25, source_kind="code"))
    return units
