# components/reflection/__init__.py
"""反思 agent 子包（D5）：把已验真任务的执行证据确定性折算为预算卡候选。

设计原则：
1. 零 LLM 自由度：候选值由纯函数从数值快照推导，模型只负责叙述，不裁决数值（D7）。
2. 只写 debug 候选区：晋升 gold / release 由三阶段治理规则把关（D5）。
3. 注册自发现：订阅者以装饰器注册到事件总线，新增反思维度无需改动装配层。
"""

import components.reflection.subscriber  # noqa: F401  # 触发事件订阅自动注册

from components.reflection.agent import BudgetReflectionAgent
from components.reflection.budget_miner import BudgetCardDraft, mine_budget_card, render_budget_card

__all__ = [
    "BudgetCardDraft",
    "BudgetReflectionAgent",
    "mine_budget_card",
    "render_budget_card",
]