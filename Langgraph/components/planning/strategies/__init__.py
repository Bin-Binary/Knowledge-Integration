# components/planning/strategies/__init__.py
from components.planning.registry import PlannerStrategyRegistry

# 自动扫描加载同包内全部 PlannerProtocol 策略实现
PlannerStrategyRegistry.discover("components.planning.strategies")

__all__ = ["PlannerStrategyRegistry"]
