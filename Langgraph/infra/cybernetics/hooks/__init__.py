from infra.cybernetics.hooks.registry import (
    CyberneticCallContext,
    CyberneticHook,
    CyberneticHookRegistry,
)

# 自动扫描加载同包内全部控制论切面插件
CyberneticHookRegistry.discover()

__all__ = [
    "CyberneticCallContext",
    "CyberneticHook",
    "CyberneticHookRegistry",
]
