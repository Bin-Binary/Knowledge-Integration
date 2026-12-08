# components/internal_knowledge/memory/ops/__init__.py
from __future__ import annotations

import importlib
import pkgutil


def discover_memory_ops() -> None:
    """自动扫描并导入 ops/ 包下的所有记忆操作插件，触发 @MemoryOperationRegistry.register 装饰器注册"""
    for _, module_name, _ in pkgutil.walk_packages(__path__, prefix=f"{__name__}."):
        short_name = module_name.rsplit(".", 1)[-1]
        if short_name.startswith("_"):
            continue
        importlib.import_module(module_name)


discover_memory_ops()
