# /components/internal_knowledge/memory/ops/promote_op.py
import asyncio
import logging
from typing import List, Set
from components.internal_knowledge.memory.router import MemoryOpContext, MemoryOperationRegistry
from components.internal_knowledge.schemas.information import Information
from components.internal_knowledge.schemas.pipeline_envelope import PipelineEnvelope
from components.internal_knowledge.schemas.resolve_problem import ResolutionOutcome, ResolveProblem
from components.internal_knowledge.schemas.source_uri import SourceScheme, SourceURI
from infra.observability import get_current_trace_id

logger = logging.getLogger(__name__)
_BG_TASKS: Set[asyncio.Task[None]] = set()


async def _bg_promote(ctx: MemoryOpContext, envelope: PipelineEnvelope) -> None:
    try:
        org_env = await ctx.global_engine.organization.organize(envelope)  # type: ignore[union-attr]
        await ctx.global_engine.storage.save(org_env)  # type: ignore[union-attr]
    except Exception as exc:
        logger.warning("[MemoryPromote] 后台候选沉淀异常 (trace_id=%s): %s", envelope.trace_id, exc)


@MemoryOperationRegistry.register("promote_to_wiki_candidate")
async def handle_promote_candidate(
    ctx: MemoryOpContext, session_id: str, info_ids: List[str], problem_context: str
) -> str:
    if ctx.global_engine is None:
        return "[PROMOTE_SKIPPED] 全局知识库引擎未装配。"

    working = ctx.pool.get(session_id)
    trace_id = get_current_trace_id() or session_id
    infos: List[Information] = []
    for iid in dict.fromkeys(i.strip() for i in info_ids if i and i.strip()):
        raw = await working.load_contents([iid])
        if raw.strip():
            uri = SourceURI(scheme=SourceScheme.CHAT, location=f"verified/{ctx.pool.sanitize_id(session_id)}", anchor=iid)
            infos.append(Information(info_id=iid, information=raw, cognizer_id="verified_promoter", topic="verified_execution", source=uri))

    if not infos:
        return f"未找到可沉淀的有效切片: {info_ids}"

    env = PipelineEnvelope(
        trace_id=trace_id,
        problem_resolution=ResolveProblem(problem_id=f"promote_{trace_id}", problem=problem_context, outcome=ResolutionOutcome.SUCCESS),
        raw_infos=infos,
    )
    task = asyncio.create_task(_bg_promote(ctx, env))
    _BG_TASKS.add(task)
    task.add_done_callback(_BG_TASKS.discard)
    return f"✅ 已将 {len(infos)} 条验证切片提交至后台知识图谱提炼队列。"
