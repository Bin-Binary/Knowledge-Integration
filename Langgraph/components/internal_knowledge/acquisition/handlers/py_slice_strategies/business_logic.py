# /components/internal_knowledge/acquisition/handlers/py_slice_strategies/business_logic.py
"""策略 1 — 业务逻辑：提取含控制流 / 状态变更 / I/O 编排的完整类或函数。"""
import ast
from typing import List, Optional, Tuple, Union

from . import (
    PySliceStrategyRegistry,
    RawChunk,
    extract_lines,
    node_line_range,
)

# 单个类不超过此行数时作为完整语义块提取；超大类则降级回按方法拆解
_MAX_WHOLE_CLASS_LINES = 180

_IO_METHOD_NAMES = frozenset({
    "execute", "executemany", "commit", "rollback",
    "save", "bulk_create", "get_or_create", "update_or_create",
    "fetchone", "fetchall", "fetchmany",
    "insert_many", "find_one", "find_many",
    "publish", "consume", "ack", "nack", "reject",
    "request", "fetch", "urlopen",
})

_IO_MODULE_NAMES = frozenset({
    "requests", "httpx", "aiohttp", "urlopen",
    "redis", "pymongo", "psycopg2", "sqlite3",
    "kafka", "pika",
})

_CONTROL_FLOW_TYPES: Tuple[type, ...] = tuple(
    t for t in [
        ast.If,
        getattr(ast, "Match", None),
        ast.For,
        ast.While,
        ast.AsyncFor,
        ast.ListComp,
        ast.SetComp,
        ast.DictComp,
        ast.GeneratorExp,
    ]
    if t is not None
)


@PySliceStrategyRegistry.register("business_logic")
def extract_business_logic(
    tree: ast.Module, lines: List[str], rel_path: str
) -> List[RawChunk]:
    chunks: List[RawChunk] = []

    def _process(body_nodes: List[ast.stmt], class_name: Optional[str] = None) -> None:
        for node in body_nodes:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if _has_business_logic(node):
                    anchor = (
                        f"method:{class_name}.{node.name}"
                        if class_name
                        else f"func:{node.name}"
                    )
                    start, end = node_line_range(node)
                    text = extract_lines(lines, start, end)
                    chunks.append((anchor, start, end, text))
            elif isinstance(node, ast.ClassDef):
                start, end = node_line_range(node)
                has_logic = any(
                    isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)) and _has_business_logic(m)
                    for m in node.body
                )
                if has_logic and (end - start + 1) <= _MAX_WHOLE_CLASS_LINES:
                    text = extract_lines(lines, start, end)
                    chunks.append((f"class:{node.name}", start, end, text))
                else:
                    _process(node.body, node.name)

    _process(tree.body)
    return chunks


def _has_business_logic(
    func_node: Union[ast.FunctionDef, ast.AsyncFunctionDef]
) -> bool:
    """检测函数体是否包含实质性控制流或外部 I/O 编排调用"""
    for stmt in func_node.body:
        for child in ast.walk(stmt):
            if isinstance(child, _CONTROL_FLOW_TYPES):
                if isinstance(child, ast.If) and _is_name_main_guard(child):
                    continue
                return True
            if isinstance(child, ast.Call) and _is_io_call(child):
                return True
    return False


def _is_name_main_guard(if_node: ast.If) -> bool:
    """排除 if __name__ == '__main__' 标准入口守卫"""
    test = if_node.test
    if not isinstance(test, ast.Compare):
        return False
    if not isinstance(test.left, ast.Name):
        return False
    return test.left.id == "__name__"


def _is_io_call(call_node: ast.Call) -> bool:
    """检测是否为外部系统 I/O 编排调用（DB / HTTP / MQ / Cache）"""
    func = call_node.func
    if isinstance(func, ast.Attribute):
        if func.attr in _IO_METHOD_NAMES:
            return True
        if isinstance(func.value, ast.Name) and func.value.id in _IO_MODULE_NAMES:
            return True
    elif isinstance(func, ast.Name):
        if func.id in _IO_MODULE_NAMES:
            return True
    return False
