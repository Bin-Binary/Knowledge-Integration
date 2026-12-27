"""引擎统一异常。全部继承 VaultError，便于调用方按层级捕获。"""


class VaultError(Exception):
    """知识底座引擎的根异常。"""


class GateViolationError(VaultError):
    """单步门禁拦截；violations 为 Violation 列表。"""

    def __init__(self, violations):
        self.violations = list(violations)
        detail = "; ".join(f"{v.gate_id}[{v.subject}] {v.message}" for v in self.violations)
        super().__init__(f"门禁拦截 {len(self.violations)} 项: {detail}")


class FrameLockedError(VaultError):
    """目标框架处于 MUTATING / BACKFILLING，标注写入被阻塞挂起。"""


class FrameInUseError(VaultError):
    """被引用框架删除被 RESTRICT 策略阻断。"""

    def __init__(self, frame_name, upstream):
        self.upstream = list(upstream)
        super().__init__(f"框架 {frame_name} 仍被引用: {self.upstream}")


class InsufficientGoldenError(VaultError):
    """黄金回归集不足，禁止原地修改 Schema。"""

    def __init__(self, frame_name, have, need):
        super().__init__(f"框架 {frame_name} 黄金集 {have} 条 < {need} 条，禁止原地修改")


class SchemaError(VaultError):
    """数据结构或配置非法（未知字段、枚举越界等）。"""


class DuplicateTargetError(VaultError):
    """同一句子上重复提交相同目标词跨度。"""
