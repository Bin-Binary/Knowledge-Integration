# /components/internal_knowledge/acquisition/handlers/py_slice_strategies/data_model.py
"""策略 3 — 数据模型与全局配置：提取 BaseModel / @dataclass / Enum / 常量（支持相邻聚合） / 路由装饰器 / 配置初始化。"""
import ast
from typing import List, Tuple

from . import (
    PySliceStrategyRegistry,
    RawChunk,
    extract_lines,
    node_line_range,
)

_MODEL_BASE_NAMES = frozenset({
    "BaseModel", "TypedDict", "NamedTuple", "BaseSettings", "Settings",
})

_ENUM_BASE_NAMES = frozenset({
    "Enum", "IntEnum", "StrEnum", "Flag", "IntFlag",
})

_MODEL_DECORATORS = frozenset({
    "dataclass", "field_validator", "model_validator", "validator",
    "computed_field",
})

_ROUTE_DECORATORS = frozenset({
    "get", "post", "put", "patch", "delete", "head", "options",
    "route", "websocket",
})

# 相邻常量允许的最大间隔行数（可跨空行与单行注释合并为同一配置块）
_CONST_MERGE_MAX_GAP = 5


@PySliceStrategyRegistry.register("data_model")
def extract_data_model(
    tree: ast.Module, lines: List[str], rel_path: str
) -> List[RawChunk]:
    chunks: List[RawChunk] = []
    const_spans: List[Tuple[int, int]] = []

    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            if _is_model_class(node) or _is_enum_class(node) or _has_decorator(node, _MODEL_DECORATORS):
                start, end = node_line_range(node)
                text = extract_lines(lines, start, end)
                chunks.append((f"model:{node.name}", start, end, text))

        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if _has_decorator(node, _ROUTE_DECORATORS):
                start, end = node_line_range(node)
                text = extract_lines(lines, start, end)
                chunks.append((f"route:{node.name}", start, end, text))

        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            if _is_constant(node) or _is_config_init(node):
                const_spans.append(node_line_range(node))

    for start, end in _merge_const_spans(const_spans, max_gap=_CONST_MERGE_MAX_GAP):
        text = extract_lines(lines, start, end)
        anchor = f"const_group:L{start}-L{end}" if end > start else f"const:L{start}"
        chunks.append((anchor, start, end, text))

    return chunks


def _merge_const_spans(
    spans: List[Tuple[int, int]], max_gap: int = 5
) -> List[Tuple[int, int]]:
    """合并相邻的模块级常量/配置区间，避免单行常量产生过多碎片切片"""
    if not spans:
        return []
    sorted_spans = sorted(spans, key=lambda s: (s[0], s[1]))
    merged: List[Tuple[int, int]] = [sorted_spans[0]]
    for start, end in sorted_spans[1:]:
        prev_start, prev_end = merged[-1]
        if start - prev_end <= max_gap + 1:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def _is_model_class(node: ast.ClassDef) -> bool:
    """检测是否继承 BaseModel / TypedDict / NamedTuple / BaseSettings"""
    for base in node.bases:
        name = _dotted_name(base)
        if name in _MODEL_BASE_NAMES:
            return True
    return False


def _is_enum_class(node: ast.ClassDef) -> bool:
    """检测是否继承 Enum / IntEnum / StrEnum / Flag / IntFlag"""
    for base in node.bases:
        name = _dotted_name(base)
        if name in _ENUM_BASE_NAMES:
            return True
    return False


def _has_decorator(node: ast.AST, names: frozenset) -> bool:
    """检测节点装饰器列表中是否包含指定名称（支持 @x / @x(...) / @obj.x 形式）"""
    dec_list = getattr(node, "decorator_list", [])
    for dec in dec_list:
        if _decorator_name(dec) in names:
            return True
    return False


def _is_constant(node: ast.AST) -> bool:
    """检测模块级常量：UPPER_CASE 名或 __dunder__ 名"""
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
        return _is_const_name(node.target.id)
    if isinstance(node, ast.Assign):
        for target in node.targets:
            if isinstance(target, ast.Name) and _is_const_name(target.id):
                return True
    return False


def _is_config_init(node: ast.AST) -> bool:
    """检测环境变量读取：os.getenv / os.environ.get"""
    if not isinstance(node, ast.Assign):
        return False
    for child in ast.walk(node.value):
        if isinstance(child, ast.Call):
            func = child.func
            if isinstance(func, ast.Attribute) and func.attr == "getenv":
                return True
            if (
                isinstance(func, ast.Attribute)
                and func.attr == "get"
                and isinstance(func.value, ast.Attribute)
                and func.value.attr == "environ"
            ):
                return True
    return False


def _is_const_name(name: str) -> bool:
    return name.isupper() or name.startswith("__") or name.endswith("__")


def _dotted_name(node: ast.AST) -> str:
    """提取基类/装饰器的点号名称（如 pydantic.BaseModel -> BaseModel）"""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _decorator_name(dec: ast.AST) -> str:
    """提取装饰器名称，支持 @dataclass / @dataclass(frozen=True) / @router.get('/x')"""
    if isinstance(dec, ast.Name):
        return dec.id
    if isinstance(dec, ast.Attribute):
        return dec.attr
    if isinstance(dec, ast.Call):
        return _decorator_name(dec.func)
    return ""
