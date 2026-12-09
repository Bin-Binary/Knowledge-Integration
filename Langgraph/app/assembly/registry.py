# app/assembly/registry.py
from __future__ import annotations

import importlib
import pkgutil
from dataclasses import dataclass, field
from typing import Any, Callable, Dict

from config import AgentSystemConfig
from schemas import AgentBusinessConfig

@dataclass
class AssemblyContext:
    """容器装配共享黑板（各阶段按 priority 顺序写入并消费服务实例）"""

    sys_cfg: AgentSystemConfig
    biz_cfg: AgentBusinessConfig
    services: Dict[str, Any] = field(default_factory=dict)

AssemblyStageFn = Callable[[AssemblyContext], None]

@dataclass(frozen=True)
class AssemblyStageSpec:
    stage_id: str
    fn: AssemblyStageFn
    priority: int = 50

class ContainerAssemblyRegistry:
    """容器装配阶段自发现目录（横向新增系统模块只需在 stages/ 下新增阶段文件）"""

    _STAGES: Dict[str, AssemblyStageSpec] = {}
    _discovered: bool = False

    @classmethod
    def register_stage(
        cls, stage_id: str, *, priority: int = 50
    ) -> Callable[[AssemblyStageFn], AssemblyStageFn]:
        def _decorator(fn: AssemblyStageFn) -> AssemblyStageFn:
            cls._STAGES[stage_id] = AssemblyStageSpec(stage_id=stage_id, fn=fn, priority=priority)
            return fn

        return _decorator

    @classmethod
    def discover(cls, package_name: str = "app.assembly.stages") -> None:
        if cls._discovered:
            return
        pkg = importlib.import_module(package_name)
        for _, mod_name, _ in pkgutil.walk_packages(pkg.__path__, prefix=f"{package_name}."):
            if not mod_name.rsplit(".", 1)[-1].startswith("_"):
                importlib.import_module(mod_name)
        cls._discovered = True

    @classmethod
    def run_all(cls, sys_cfg: AgentSystemConfig, biz_cfg: AgentBusinessConfig) -> AssemblyContext:
        cls.discover()
        ctx = AssemblyContext(sys_cfg=sys_cfg, biz_cfg=biz_cfg)
        for spec in sorted(cls._STAGES.values(), key=lambda s: s.priority):
            spec.fn(ctx)
        return ctx
