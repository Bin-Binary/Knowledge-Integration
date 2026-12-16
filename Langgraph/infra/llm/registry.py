# /infra/llm/registry.py
from __future__ import annotations

from typing import Callable, Dict, Sequence, Tuple, Type

from infra.llm.protocols import ModelRecoveryStrategyProtocol

DEFAULT_MODEL_RECOVERY_ORDER = (
    "transient_gateway_400_retry",      # L0: 瞬态重发
    "tool_call_chunking_nudge",          # L1: 注入分批指令（bind_tools场景）
    "backup_model_failover",             # L2: 切备用模型
    "chunked_structured_fallback",       # L3: 结构化分片降级（structured_output场景）
)


class ModelRecoveryRegistry:
    """模型驱动级恢复策略注册中心（显式登记 + 顺序配置装配）"""

    _STRATEGIES: Dict[str, Type[ModelRecoveryStrategyProtocol]] = {}

    @classmethod
    def register(
        cls, name: str
    ) -> Callable[[Type[ModelRecoveryStrategyProtocol]], Type[ModelRecoveryStrategyProtocol]]:
        def _decorator(
            strategy_cls: Type[ModelRecoveryStrategyProtocol],
        ) -> Type[ModelRecoveryStrategyProtocol]:
            cls._STRATEGIES[name] = strategy_cls
            return strategy_cls

        return _decorator

    @classmethod
    def build_pipeline(
        cls,
        order: Sequence[str] = DEFAULT_MODEL_RECOVERY_ORDER,
    ) -> Tuple[ModelRecoveryStrategyProtocol, ...]:
        instances: list[ModelRecoveryStrategyProtocol] = []
        for name in order:
            strategy_cls = cls._STRATEGIES.get(name)
            if strategy_cls is None:
                raise KeyError(
                    f"未注册的模型恢复策略: '{name}'，当前已注册: {list(cls._STRATEGIES.keys())}"
                )
            instances.append(strategy_cls())
        return tuple(instances)
