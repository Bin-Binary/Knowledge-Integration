# /infra/llm/registry.py
from __future__ import annotations

from typing import Callable, Dict, Sequence, Tuple, Type

from infra.llm.protocols import ModelRecoveryStrategyProtocol

DEFAULT_MODEL_RECOVERY_ORDER: Tuple[str, ...] = (
    "transient_gateway_400_retry",
    "backup_model_failover",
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
