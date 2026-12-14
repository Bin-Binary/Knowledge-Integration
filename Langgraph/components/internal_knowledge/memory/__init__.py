# components/internal_knowledge/memory/__init__.py
"""同构记忆引擎运行时子包（Isomorphic Memory Runtime）。

设计原则：
1. 注册驱动（OCP）：所有记忆操作均以独立算子插件挂载至 `MemoryOperationRegistry`，新增操作零改动核心门面。
2. 双轨物理隔离：会话级工作记忆隔离在 `runtime_memory/{session_id}/` 毫秒级直写 L1；长期沉淀异步写入 `llm_wiki/debug/`。
3. 门面收敛：向上实现 `protocols.RuntimeMemoryProtocol`，对外仅暴露调度器与上下文载体。
"""

import components.internal_knowledge.memory.ops  # noqa: F401  # 触发操作插件自动发现注册
import components.internal_knowledge.memory.bus_subscriber

from components.internal_knowledge.memory.router import (
    IsomorphicMemoryRouter,
    MemoryOpContext,
    MemoryOperationRegistry,
)
from components.internal_knowledge.memory.session_pool import SessionVaultPool
from components.internal_knowledge.memory.user_store import (
    UserFoldReport,
    UserMemoryStore,
    get_user_memory_store,
)

__all__ = [
    "IsomorphicMemoryRouter",
    "MemoryOpContext",
    "MemoryOperationRegistry",
    "SessionVaultPool",
    "UserFoldReport",
    "UserMemoryStore",
    "get_user_memory_store",
]
