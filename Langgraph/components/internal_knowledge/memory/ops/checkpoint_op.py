# components/internal_knowledge/memory/ops/checkpoint_op.py
from __future__ import annotations

from typing import Dict, List

from components.internal_knowledge.memory.router import MemoryOpContext, MemoryOperationRegistry
from components.internal_knowledge.schemas.information import Information
from components.internal_knowledge.schemas.source_uri import SourceScheme, SourceURI
from components.internal_knowledge.utils import generate_info_id
from infra.observability import get_current_trace_id

def _checkpoint_uri_and_id(ctx: MemoryOpContext, session_id: str, step_id: int) -> tuple[SourceURI, str]:
    topic = f"dag_checkpoint:step_{step_id}"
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
        topic=f"dag_checkpoint:step_{step_id}",
        source=uri,
    )
    await storage.save_informations([info], trace_id=get_current_trace_id() or session_id)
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
        raw = await storage.load_contents([info_id])
        if raw and raw.strip():
            # 剥离 LocalMarkdownStorage 可能附加的卡片头，提取纯净 JSON 块
            start = raw.find("{")
            end = raw.rfind("}")
            if start != -1 and end > start:
                restored[sid] = raw[start : end + 1]
    return restored
