"""日志切片子策略注册中心（自发现 + 按名裁剪，零领域依赖）。"""
from __future__ import annotations

import importlib
import pkgutil
from pathlib import Path
from typing import Callable, ClassVar, Dict, List, Optional, Sequence, Tuple

RawChunk = Tuple[str, int, int, str]
LogSliceStrategyFn = Callable[[List[str], str, Sequence[str], int], List[RawChunk]]


class LogSliceStrategyRegistry:
    """子策略注册表：策略签名固定为 (lines, log_name, keywords, window_radius) -> RawChunk 列表"""

    _strategies: ClassVar[Dict[str, LogSliceStrategyFn]] = {}
    _discovered: ClassVar[bool] = False

    @classmethod
    def register(cls, name: str) -> Callable[[LogSliceStrategyFn], LogSliceStrategyFn]:
        def wrapper(fn: LogSliceStrategyFn) -> LogSliceStrategyFn:
            if name in cls._strategies and cls._strategies[name] is not fn:
                raise ValueError(f"日志子策略注册冲突：已存在名为 '{name}' 的策略")
            cls._strategies[name] = fn
            return fn

        return wrapper

    @classmethod
    def discover(cls) -> None:
        if cls._discovered:
            return
        pkg_dir = Path(__file__).resolve().parent / "strategies"
        package = __name__.rpartition(".")[0]
        for mod_info in pkgutil.iter_modules([str(pkg_dir)]):
            if not mod_info.name.startswith("_"):
                importlib.import_module(f"{package}.strategies.{mod_info.name}")
        cls._discovered = True

    @classmethod
    def resolve(cls, enabled_names: Optional[Sequence[str]] = None) -> List[LogSliceStrategyFn]:
        cls.discover()
        if enabled_names is not None:
            missing = [n for n in enabled_names if n not in cls._strategies]
            if missing:
                raise KeyError(f"未找到日志子策略: {missing}")
            return [cls._strategies[n] for n in enabled_names]
        return list(cls._strategies.values())

    @classmethod
    def names(cls) -> List[str]:
        cls.discover()
        return sorted(cls._strategies)