# components/internal_knowledge/memory/ops/search_read_op.py
import re
from typing import List

from components.internal_knowledge.memory.router import MemoryOpContext, MemoryOperationRegistry
from protocols import MemorySearchScope

_HEADLINE_RE = re.compile(r"^(?:#\s+|>\s*\[!(?:abstract|quote|note)\].*\n>\s*)(.+)$", re.MULTILINE)
HEADLINE_MAX_CHARS = 120
HEADLINE_MAX_PARTS = 2


def _headline(text: str) -> str:
    matches = _HEADLINE_RE.findall(text)
    joined = " — ".join(m.strip() for m in matches[:HEADLINE_MAX_PARTS])
    return joined or text[:HEADLINE_MAX_CHARS].replace("\n", " ").strip()


def _resolve_targets(ctx: MemoryOpContext, session_id: str, scope: MemorySearchScope) -> List[tuple]:
    targets: List[tuple] = []
    if scope in ("working", "all"):
        targets.append(("当前会话工作记忆命中", ctx.pool.get(session_id)))
    if scope in ("global", "all") and ctx.global_storage is not None:
        targets.append(("全局长期知识库命中", ctx.global_storage))
    return targets


@MemoryOperationRegistry.register("search")
async def handle_search(
    ctx: MemoryOpContext, session_id: str, query: str, scope: MemorySearchScope = "all", top_k: int = 6
) -> str:
    sections: List[str] = []
    for title, store in _resolve_targets(ctx, session_id, scope):
        ids = store.search_informations(query, top_k)
        if not ids:
            continue
        infos = store.load_informations(ids)
        lines = [f"### [{title}]"]
        for info in infos:
            lines.append(f"- `{info.info_id}`: {_headline(info.information)}")
        sections.append("\n".join(lines))

    return "\n\n".join(sections) if sections else f"未检索到与「{query}」匹配的记忆条目。"


@MemoryOperationRegistry.register("read_refs")
async def handle_read_refs(ctx: MemoryOpContext, session_id: str, artifact_ids: List[str]) -> str:
    deduped = list(dict.fromkeys(aid.strip() for aid in artifact_ids if aid and aid.strip()))
    blocks: List[str] = []
    missing: List[str] = []

    working_infos = ctx.pool.get(session_id).load_informations(deduped)
    found = {info.info_id for info in working_infos}
    blocks.extend(info.information.strip() for info in working_infos if info.information.strip())
    missing = [aid for aid in deduped if aid not in found]

    if missing and ctx.global_storage is not None:
        global_infos = ctx.global_storage.load_informations(missing)
        blocks.extend(info.information.strip() for info in global_infos if info.information.strip())
        loaded = {info.info_id for info in global_infos}
        missing = [aid for aid in missing if aid not in loaded]

    if missing:
        blocks.append(f"[提示] 以下引用 ID 未找到对应卡片: {', '.join(missing)}")
    return "\n\n".join(blocks)