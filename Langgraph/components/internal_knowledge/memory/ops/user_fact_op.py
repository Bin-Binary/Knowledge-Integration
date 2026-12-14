# /components/internal_knowledge/memory/ops/user_fact_op.py
"""L3 用户级记忆算子：跨会话事实写入与画像读取（纯委派 UserMemoryStore，零业务裁决）"""
from __future__ import annotations

from typing import Optional

from components.internal_knowledge.memory.router import MemoryOpContext, MemoryOperationRegistry
from infra.observability import emit_component_status, get_current_session_id, get_current_trace_id

_PROFILE_FACT_LIMIT = 40


@MemoryOperationRegistry.register("store_user_fact")
async def handle_store_user_fact(
    ctx: MemoryOpContext,
    tenant_id: str,
    user_id: str,
    fact: str,
    fact_key: Optional[str] = None,
    source_session: Optional[str] = None,
    source_trace: Optional[str] = None,
) -> str:
    if ctx.user_store is None:
        return "[L3_DISABLED] 用户级记忆后端未装配，本次事实未写入（可继续正常作答）。"
    clean_fact = (fact or "").strip()
    if not clean_fact:
        return "参数错误: fact 不能为空"

    event_id, written = ctx.user_store.append_fact(
        tenant_id=tenant_id,
        user_id=user_id,
        fact=clean_fact,
        fact_key=fact_key,
        source_session=source_session or get_current_session_id(),
        source_trace=source_trace or get_current_trace_id(),
    )
    user_key = ctx.user_store.user_key(tenant_id, user_id)
    if not written:
        return f"[L3_IDEMPOTENT] 事件 {event_id} 已存在，未重复写入（user_key={user_key}）。"

    emit_component_status(
        f"👤 **[用户级记忆落盘]** user_key={user_key} event={event_id}\n",
        phase="user_memory_store",
    )
    return (
        f"[L3_STORED] 事件 {event_id} 已追加至用户级记忆（user_key={user_key}，tenant={tenant_id}）；"
        f"同一 (tenant_id, user_id) 的后续请求会以 user_profile['l3_facts'] 注入该事实。"
    )


@MemoryOperationRegistry.register("read_user_profile")
async def handle_read_user_profile(ctx: MemoryOpContext, tenant_id: str, user_id: str) -> str:
    if ctx.user_store is None:
        return "[L3_DISABLED] 用户级记忆后端未装配。"

    profile = ctx.user_store.load_profile(tenant_id, user_id)
    if not profile and ctx.user_store.load_events(tenant_id, user_id):
        profile = ctx.user_store.fold(tenant_id, user_id)
    facts = profile.get("facts") if isinstance(profile, dict) else None
    if not isinstance(facts, dict) or not facts:
        return f"[L3_EMPTY] 用户 {user_id} 暂无已折叠的长期事实。"

    lines = []
    for key, item in sorted(facts.items())[:_PROFILE_FACT_LIMIT]:
        value = item.get("fact") if isinstance(item, dict) else item
        lines.append(f"- {key}: {value}")
    omitted = max(0, len(facts) - _PROFILE_FACT_LIMIT)
    header = (
        f"[L3_PROFILE] user_key={profile.get('user_key')} 事实数={profile.get('fact_count')} "
        f"更新于={profile.get('updated_at')}"
    )
    tail = f"\n（另有 {omitted} 条事实因篇幅限制未展示）" if omitted else ""
    return header + "\n" + "\n".join(lines) + tail