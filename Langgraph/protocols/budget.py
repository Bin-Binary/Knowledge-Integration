# protocols/budget.py
"""预算能力协议（D14 相位 2）：让执行器在不重建中间件的前提下接受逐任务轮次预算。"""
from __future__ import annotations

from typing import Optional, Protocol, runtime_checkable


@runtime_checkable
class BudgetAwareWorkerProtocol(Protocol):
    """执行器侧最小预算契约：只接收运行期轮次上限，静态档位仍由配置兜底"""

    def apply_budget(self, *, max_rounds: Optional[int] = None) -> None: ...


__all__ = ["BudgetAwareWorkerProtocol"]