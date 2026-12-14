# /components/internal_knowledge/memory/router.py
from __future__ import annotations

import inspect
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, List, Optional

from components.internal_knowledge.memory.session_pool import SessionVaultPool
from components.internal_knowledge.memory.user_store import UserMemoryStore
from components.internal_knowledge.protocols import InternalKnowledgeEngineProtocol, KnowledgeStorageProtocol
from protocols import MemorySearchScope, RuntimeMemoryProtocol


@dataclass(frozen=True)
class MemoryOpContext:
    """运行时记忆操作上下文（供各注册算子按需取用）"""

    pool: SessionVaultPool
    global_storage: Optional[KnowledgeStorageProtocol] = None
    global_engine: Optional[InternalKnowledgeEngineProtocol] = None
    user_store: Optional[UserMemoryStore] = None


MemoryOpHandler = Callable[..., Awaitable[Any]]


class MemoryOperationRegistry:
    """运行时记忆操作自发现注册中心"""

    _HANDLERS: Dict[str, MemoryOpHandler] = {}

    @classmethod
    def register(cls, op_name: str) -> Callable[[MemoryOpHandler], MemoryOpHandler]:
        def _decorator(fn: MemoryOpHandler) -> MemoryOpHandler:
            cls._HANDLERS[op_name] = fn
            return fn

        return _decorator

    @classmethod
    async def dispatch(cls, op_name: str, ctx: MemoryOpContext, **kwargs: Any) -> str:
        handler = cls._HANDLERS.get(op_name)
        if handler is None:
            raise KeyError(f"未注册的记忆操作: '{op_name}'")
        sig = inspect.signature(handler)
        call_kwargs = {k: v for k, v in kwargs.items() if k in sig.parameters}
        if "ctx" in sig.parameters:
            call_kwargs["ctx"] = ctx
        return await handler(**call_kwargs)


class IsomorphicMemoryRouter(RuntimeMemoryProtocol):
    """极简门面（实现 RuntimeMemoryProtocol），零业务逻辑，全权委派给注册操作"""

    def __init__(self, ctx: MemoryOpContext) -> None:
        self._ctx = ctx

    async def store_note(self, *, session_id: str, topic: str, summary: str, content: str) -> str:
        return await MemoryOperationRegistry.dispatch(
            "store_note", self._ctx, session_id=session_id, topic=topic, summary=summary, content=content
        )

    async def search(
        self, *, session_id: str, query: str, scope: MemorySearchScope = "all", top_k: int = 6
    ) -> str:
        return await MemoryOperationRegistry.dispatch(
            "search", self._ctx, session_id=session_id, query=query, scope=scope, top_k=top_k
        )

    async def read_refs(self, *, session_id: str, artifact_ids: List[str]) -> str:
        return await MemoryOperationRegistry.dispatch(
            "read_refs", self._ctx, session_id=session_id, artifact_ids=artifact_ids
        )

    async def promote_to_wiki_candidate(
        self, *, session_id: str, info_ids: List[str], problem_context: str
    ) -> str:
        return await MemoryOperationRegistry.dispatch(
            "promote_to_wiki_candidate",
            self._ctx,
            session_id=session_id,
            info_ids=info_ids,
            problem_context=problem_context,
        )

    async def store_user_fact(
        self,
        *,
        tenant_id: str,
        user_id: str,
        fact: str,
        fact_key: Optional[str] = None,
    ) -> str:
        """跨会话写入用户级事实（L3）：身份键由调用方显式传入，禁止从 session_id 推导"""
        return await MemoryOperationRegistry.dispatch(
            "store_user_fact",
            self._ctx,
            tenant_id=tenant_id,
            user_id=user_id,
            fact=fact,
            fact_key=fact_key,
        )

    async def read_user_profile(self, *, tenant_id: str, user_id: str) -> str:
        """读取用户级折叠画像快照（L3）：只读，缺失快照时按事件流即时折叠"""
        return await MemoryOperationRegistry.dispatch(
            "read_user_profile", self._ctx, tenant_id=tenant_id, user_id=user_id
        )

    async def dispatch_op(self, op_name: str, **kwargs: Any) -> Any:
        """通用动态算子委派入口（供内部组件调用扩展注册的操作，如 checkpoint_op）"""
        return await MemoryOperationRegistry.dispatch(op_name, self._ctx, **kwargs)
