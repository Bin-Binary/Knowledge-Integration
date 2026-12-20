# components/internal_knowledge/memory/ops/checkpoint_op.py
from __future__ import annotations

from typing import Dict, List, Tuple

from components.internal_knowledge.memory.router import MemoryOpContext, MemoryOperationRegistry
from components.internal_knowledge.schemas.information import Information
from components.internal_knowledge.schemas.source_uri import SourceScheme, SourceURI
from components.internal_knowledge.utils import generate_info_id

CHECKPOINT_TOPIC_TEMPLATE = "dag_checkpoint:step_{step_id}"


def _checkpoint_uri_and_id(ctx: MemoryOpContext, session_id: str, step_id: int) -> Tuple[SourceURI, str]:
    topic = CHECKPOINT_TOPIC_TEMPLATE.format(step_id=step_id)
    uri = SourceURI(
        scheme=SourceScheme.CHAT,
        location=f"runtime/{ctx.pool.sanitize_id(session_id)}",
        anchor=topic,
    )
    # 传入固定 fallback_content="" 确保仅由 uri + slice_identity 生成确定性 info_id
    info_id = generate_info_id(uri, slice_identity=topic, fallback_content="")
    return uri, info_id


@MemoryOperationRegistry.register("save_step_checkpoint")
async def handle_save_checkpoint(
    ctx: MemoryOpContext, session_id: str, step_id: int, record_json: str
) -> str:
    storage = ctx.pool.get(session_id)
    uri, info_id = _checkpoint_uri_and_id(ctx, session_id, step_id)
    info = Information(
        info_id=info_id,
        information=record_json,
        cognizer_id="dag_dispatcher",
        topic=CHECKPOINT_TOPIC_TEMPLATE.format(step_id=step_id),
        source=uri,
    )
    storage.save_informations([info])
    return info_id


@MemoryOperationRegistry.register("load_step_checkpoints")
async def handle_load_checkpoints(
    ctx: MemoryOpContext, session_id: str, step_ids: List[int]
) -> Dict[int, str]:
    """按候选 step_ids 确定性精确加载历史已封存的 StepExecutionRecord JSON"""
    storage = ctx.pool.get(session_id)
    restored: Dict[int, str] = {}
    for sid in step_ids:
        _, info_id = _checkpoint_uri_and_id(ctx, session_id, sid)
        loaded = storage.load_informations([info_id])
        if not loaded:
            continue
        raw = loaded[0].information.strip()
        start = raw.find("{")
        end = raw.rfind("}")
        if start != -1 and end > start:
            restored[sid] = raw[start : end + 1]
    return restored