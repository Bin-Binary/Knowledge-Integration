# components/internal_knowledge/memory/ops/session_meta_op.py
"""会话级元数据算子：声明 risk_profile，供磁盘 TTL GC 分档使用。

算子只做参数规整与委派，真正的落盘由 SessionVaultPool 完成，保持单一职责。
"""
from __future__ import annotations

from typing import Any

from components.internal_knowledge.memory.router import MemoryOpContext, MemoryOperationRegistry


def _normalize_profile(value: Any) -> str:
    raw = getattr(value, "name", value)
    return str(raw or "").strip().upper()


@MemoryOperationRegistry.register("declare_session_profile")
async def handle_declare_session_profile(
    ctx: MemoryOpContext, session_id: str, risk_profile: Any
) -> str:
    profile = _normalize_profile(risk_profile)
    if not profile:
        return ""
    ctx.pool.declare_risk_profile(session_id, profile)
    return profile
