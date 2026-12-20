# /components/internal_knowledge/memory/ops/promote_op.py
"""验真切片沉淀算子：把会话工作记忆中的 golden_info_ids 异步晋升为全局草稿框架。"""
from __future__ import annotations

import asyncio
import logging
from typing import List, Sequence, Set

from components.internal_knowledge.memory.router import MemoryOpContext, MemoryOperationRegistry
from components.internal_knowledge.schemas.information import Information
from components.internal_knowledge.schemas.source_uri import SourceScheme, SourceURI
from infra.observability import get_current_trace_id

logger = logging.getLogger(__name__)
_BG_TASKS: Set[asyncio.Task] = set()
PROMOTE_COGNIZER_ID = "verified_promoter"
PROMOTE_TOPIC = "verified_execution"
DRAFT_STATUS = "draft"


async def _bg_promote(ctx: MemoryOpContext, infos: List[Information]) -> None:
    """后台异步晋升：优先走知识底座提炼草稿框架，未装配引擎时降级为证据落盘"""
    try:
        engine = getattr(ctx, "global_engine", None)
        if engine is not None and hasattr(engine, "extract_and_store"):
            await engine.extract_and_store(infos, status=DRAFT_STATUS)
            return
        if ctx.global_storage is not None:
            await asyncio.to_thread(ctx.global_storage.save_informations, infos)
    except Exception as exc:
        logger.warning("[MemoryPromote] 后台候选沉淀异常: %s", exc)


def _collect_infos(
    ctx: MemoryOpContext, session_id: str, info_ids: Sequence[str]
) -> List[Information]:
    """从会话平铺存储水合原文，改写为全局晋升证据（缺失项静默跳过）"""
    infos: List[Information] = []
    for iid in dict.fromkeys(i.strip() for i in info_ids if i and i.strip()):
        loaded = ctx.pool.get(session_id).load_informations([iid])
        if not loaded:
            continue
        uri = SourceURI(
            scheme=SourceScheme.CHAT,
            location=f"verified/{ctx.pool.sanitize_id(session_id)}",
            anchor=iid,
        )
        infos.append(
            Information(
                info_id=iid,
                information=loaded[0].information,
                cognizer_id=PROMOTE_COGNIZER_ID,
                topic=PROMOTE_TOPIC,
                source=uri,
            )
        )
    return infos


@MemoryOperationRegistry.register("promote_to_wiki_candidate")
async def handle_promote_candidate(
    ctx: MemoryOpContext, session_id: str, info_ids: List[str], problem_context: str
) -> str:
    if ctx.global_storage is None:
        return "[PROMOTE_SKIPPED] 全局知识库存储未装配。"

    trace_id = get_current_trace_id() or session_id
    infos = _collect_infos(ctx, session_id, info_ids)
    if not infos:
        return f"未找到可沉淀的有效切片: {info_ids}"

    task = asyncio.create_task(_bg_promote(ctx, infos))
    _BG_TASKS.add(task)
    task.add_done_callback(_BG_TASKS.discard)
    return f"✅ 已将 {len(infos)} 条验证切片提交至后台知识沉淀队列 (trace_id={trace_id})。"