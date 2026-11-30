# /components/internal_knowledge/acquisition/handlers/py_slice_strategies/exception_boundary.py
"""策略 2 — 异常捕获与长尾边界：提取 try/except、raise、高危日志、assert、防御性校验。"""
import ast
from typing import List

from . import (
    PySliceStrategyRegistry,
    RawChunk,
    extract_lines,
    node_line_range,
)

_LOGGING_METHODS = frozenset({"error", "exception", "critical", "warning"})
_LOGGING_NAMES = frozenset({
    "logging", "logger", "log", "_logger", "LOGGER", "LOG",
})

_CONTEXT_LINES = 3
_GUARD_MAX_LINES = 10


@PySliceStrategyRegistry.register("exception_boundary")
def extract_exception_boundary(
    tree: ast.Module, lines: List[str], rel_path: str
) -> List[RawChunk]:
    chunks: List[RawChunk] = []
    total = len(lines)

    for node in ast.walk(tree):
        if isinstance(node, ast.Try):
            start, end = node_line_range(node)
            text = extract_lines(lines, start, end)
            chunks.append((f"try:L{start}", start, end, text))

        elif isinstance(node, ast.Assert):
            start, end = node_line_range(node)
            ctx_start = max(1, start - _CONTEXT_LINES)
            ctx_end = min(total, end + _CONTEXT_LINES)
            text = extract_lines(lines, ctx_start, ctx_end)
            chunks.append((f"assert:L{start}", ctx_start, ctx_end, text))

        elif isinstance(node, ast.Call) and _is_logging_call(node):
            start, end = node_line_range(node)
            ctx_start = max(1, start - _CONTEXT_LINES)
            ctx_end = min(total, end + _CONTEXT_LINES)
            text = extract_lines(lines, ctx_start, ctx_end)
            chunks.append((f"log:L{start}", ctx_start, ctx_end, text))

        elif isinstance(node, ast.If) and _is_validation_guard(node):
            start, end = node_line_range(node)
            if end - start <= _GUARD_MAX_LINES:
                text = extract_lines(lines, start, end)
                chunks.append((f"guard:L{start}", start, end, text))

    return chunks


def _is_logging_call(call_node: ast.Call) -> bool:
    """检测高危级别日志调用：logger.error / logging.exception / self._logger.warning 等"""
    func = call_node.func
    if not isinstance(func, ast.Attribute):
        return False
    if func.attr not in _LOGGING_METHODS:
        return False
    obj = func.value
    if isinstance(obj, ast.Name) and obj.id in _LOGGING_NAMES:
        return True
    if isinstance(obj, ast.Attribute) and obj.attr in _LOGGING_NAMES:
        return True
    return False


def _is_validation_guard(if_node: ast.If) -> bool:
    """检测防御性校验：if 体直接包含 return / raise（非嵌套块内）"""
    for stmt in if_node.body:
        if isinstance(stmt, (ast.Return, ast.Raise)):
            return True
    for stmt in getattr(if_node, "orelse", []):
        if isinstance(stmt, (ast.Return, ast.Raise)):
            return True
    return False
