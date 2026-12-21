# /components/internal_knowledge/memory/ops/promote_op.py
"""验真切片沉淀算子：把会话工作记忆中的 golden_info_ids 异步晋升为全局草稿框架。

二阶知识演化约束：草稿框架不得由本算子直接改写为 verified，晋升裁决权收归
KnowledgeGateGovernor（参数可执行性 + 跨框架收敛双校验通过后才触达晋升桥梁）。
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, List, Sequence, Set

from components.internal_knowledge.memory.router import MemoryOpContext, MemoryOperationRegistry
from components.internal_knowledge.schemas.information import Information
from components.internal_knowledge.schemas.source_uri import SourceScheme, SourceURI
from infra.cybernetics import KnowledgeGateGovernor
from infra.observability import get_current_trace_id

logger = logging.getLogger(__name__)
_BG_TASKS: Set[asyncio.Task] = set()
PROMOTE_COGNIZER_ID = "verified_promoter"
PROMOTE_TOPIC = "verified_execution"
DRAFT_STATUS = "draft"
VERIFIED_STATUS = "verified"


def _gate_promote(engine: Any, infos: Sequence[Information], frame_names: Sequence[str]) -> None:
    """二阶准入：草稿候选逐个送闸门，只有通过双校验的候选才被晋升为生产规则"""
    promoter = getattr(engine, "promote_frame", None)
    if not callable(promoter):
        logger.warning("[MemoryPromote] 引擎未提供 promote_frame，候选停留在草稿态")
        return
    governor = KnowledgeGateGovernor(promote=promoter)
    verified_frames = engine.list_frames(status=VERIFIED_STATUS)
    drafts: Dict[str, Any] = {
        frame.frame_name: frame for frame in engine.list_frames(status=DRAFT_STATUS)
    }
    evidence_text = "\n".join(info.information for info in infos)
    for frame_name in dict.fromkeys(frame_names):
        candidate = drafts.get(frame_name)
        if candidate is None:
            continue
        admission = governor.admit(
            governor.freeze(candidate),
            verified_frames=verified_frames,
            evidence_text=evidence_text,
        )
        if admission.rejected:
            logger.warning(
                "[MemoryPromote] 二阶闸门拦截 %s | %s",
                frame_name,
                "；".join(admission.reasons),
            )


async def _bg_promote(ctx: MemoryOpContext, infos: List[Information]) -> None:
    """后台异步晋升：优先走知识底座提炼草稿框架，未装配引擎时降级为证据落盘"""
    try:
        engine = getattr(ctx, "global_engine", None)
        if engine is not None and hasattr(engine, "extract_and_store"):
            receipts = await engine.extract_and_store(infos, status=DRAFT_STATUS) or ()
            names = [
                name
                for receipt in receipts
                for name in (getattr(receipt, "saved_locations", ()) or ())
            ]
            if names:
                await asyncio.to_thread(_gate_promote, engine, infos, names)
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