"""日志切片策略包：模块导入即触发 @LogSliceStrategyRegistry.register 自注册。"""
from __future__ import annotations

import importlib
import pkgutil
from pathlib import Path

_pkg_dir = Path(__file__).resolve().parent

for _module_info in pkgutil.iter_modules([str(_pkg_dir)]):
    if not _module_info.name.startswith("_"):
        importlib.import_module(f"{__name__}.{_module_info.name}")