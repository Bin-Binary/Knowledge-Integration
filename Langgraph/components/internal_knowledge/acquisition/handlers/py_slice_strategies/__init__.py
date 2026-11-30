# /components/internal_knowledge/acquisition/handlers/py_slice_strategies/__init__.py
"""Python 切片子策略自发现注册中心。

子策略为纯函数，签名：(tree, lines, rel_path) -> List[RawChunk]
仅负责从 AST 筛选高价值节点，不做窗口切片 / 上下文注入 / info_id 生成（由入口统一后处理）。
"""
import ast
import importlib
import pkgutil
from pathlib import Path
from typing import Callable, ClassVar, Dict, List, Optional, Sequence, Tuple

RawChunk = Tuple[str, int, int, str]
PySliceStrategyFn = Callable[[ast.Module, List[str], str], List[RawChunk]]


class PySliceStrategyRegistry:
    """Python 切片子策略自发现注册中心（复刻 AcquisitionPluginRegistry 范式）。"""

    _strategies: ClassVar[Dict[str, PySliceStrategyFn]] = {}
    _discovered: ClassVar[bool] = False

    @classmethod
    def register(cls, name: str) -> Callable[[PySliceStrategyFn], PySliceStrategyFn]:
        """装饰器：声明子策略的唯一标识名"""

        def wrapper(fn: PySliceStrategyFn) -> PySliceStrategyFn:
            if name in cls._strategies and cls._strategies[name] is not fn:
                raise ValueError(f"子策略注册冲突：已存在名为 '{name}' 的策略")
            cls._strategies[name] = fn
            return fn

        return wrapper

    @classmethod
    def discover(cls) -> None:
        """幂等扫描子策略包，自动触发 @register 装饰器"""
        if cls._discovered:
            return
        pkg_dir = Path(__file__).resolve().parent
        for mod_info in pkgutil.iter_modules([str(pkg_dir)]):
            if not mod_info.name.startswith("_"):
                importlib.import_module(f"{__name__}.{mod_info.name}")
        cls._discovered = True

    @classmethod
    def resolve(
        cls, enabled_names: Optional[Sequence[str]] = None
    ) -> List[PySliceStrategyFn]:
        """解析并返回启用的子策略函数列表（None 表示全启用）"""
        cls.discover()
        if enabled_names is not None:
            missing = [n for n in enabled_names if n not in cls._strategies]
            if missing:
                raise KeyError(
                    f"未找到子策略: {missing}，当前已注册: {list(cls._strategies.keys())}"
                )
            return [cls._strategies[n] for n in enabled_names]
        return list(cls._strategies.values())


def node_line_range(node: ast.AST) -> Tuple[int, int]:
    """获取节点起始/结束行号（含装饰器起始行）"""
    start = node.lineno
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        for dec in node.decorator_list:
            start = min(start, dec.lineno)
    end = getattr(node, "end_lineno", None) or node.lineno
    return start, end


def extract_lines(lines: List[str], start: int, end: int) -> str:
    """从源码行列表中提取指定行范围的文本（1-indexed, inclusive）"""
    return "\n".join(lines[start - 1 : end])


__all__ = [
    "PySliceStrategyRegistry",
    "RawChunk",
    "PySliceStrategyFn",
    "node_line_range",
    "extract_lines",
]
