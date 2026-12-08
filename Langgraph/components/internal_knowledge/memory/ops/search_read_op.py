# components/internal_knowledge/memory/ops//search_read_op.py
import re
from typing import List
from components.internal_knowledge.memory.router import MemoryOpContext, MemoryOperationRegistry
from components.internal_knowledge.schemas.pipeline_envelope import PipelineEnvelope
from components.internal_knowledge.schemas.resolve_problem import ResolveProblem
from infra.observability import get_current_trace_id
from protocols import MemorySearchScope

_HEADLINE_RE = re.compile(r"^(?:#\s+|>\s*\[!(?:abstract|quote|note)\].*\n>\s*)(.+)$", re.MULTILINE)


def _headline(text: str) -> str:
    matches = _HEADLINE_RE.findall(text)
    return " — ".join(m.strip() for m in matches[:2]) or text[:120].replace("\n", " ").strip()


@MemoryOperationRegistry.register("search")
async def handle_search(
    ctx: MemoryOpContext, session_id: str, query: str, scope: MemorySearchScope = "all", top_k: int = 6
) -> str:
    trace_id = get_current_trace_id() or session_id
    probe = PipelineEnvelope(
        trace_id=trace_id,
        problem_resolution=ResolveProblem(problem_id=f"search_{trace_id}", problem=query),
    )
    sections: List[str] = []
    targets = []
    if scope in ("working", "all"):
        targets.append(("当前会话工作记忆命中", ctx.pool.get(session_id)))
    if scope in ("global", "all") and ctx.global_storage is not None:
        targets.append(("全局长期知识库命中", ctx.global_storage))

    for title, store in targets:
        res_env = await store.retrieve(probe)
        ids = res_env.problem_resolution.resolutions[:top_k] if res_env.problem_resolution else []
        if ids:
            lines = [f"### [{title}]"]
            for aid in ids:
                raw = await store.load_contents([aid])
                lines.append(f"- `{aid}`: {_headline(raw) if raw else aid}")
            sections.append("\n".join(lines))

    return "\n\n".join(sections) if sections else f"未检索到与「{query}」匹配的记忆条目。"


@MemoryOperationRegistry.register("read_refs")
async def handle_read_refs(ctx: MemoryOpContext, session_id: str, artifact_ids: List[str]) -> str:
    deduped = list(dict.fromkeys(aid.strip() for aid in artifact_ids if aid and aid.strip()))
    working = ctx.pool.get(session_id)
    blocks: List[str] = []
    missing: List[str] = []

    for aid in deduped:
        txt = await working.load_contents([aid])
        (blocks.append(txt.strip()) if txt.strip() else missing.append(aid))

    if missing and ctx.global_storage is not None:
        g_txt = await ctx.global_storage.load_contents(missing)
        if g_txt.strip():
            blocks.append(g_txt.strip())
            missing = [m for m in missing if f"=== 知识卡片 [{m}] ===" not in g_txt]

    if missing:
        blocks.append(f"[提示] 以下引用 ID 未找到对应卡片: {', '.join(missing)}")
    return "\n\n".join(blocks)
