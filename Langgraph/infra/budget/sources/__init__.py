"""预算卡片来源包（自发现）。

新增来源：在本目录新增模块，用 @BudgetCardSourceRegistry.register(name=..., level=...) 装饰工厂函数，
解析器与装配层无需任何改动。
"""