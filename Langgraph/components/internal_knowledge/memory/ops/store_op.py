# /components/internal_knowledge/memory/ops/store_op.py
from components.internal_knowledge.memory.router import MemoryOpContext, MemoryOperationRegistry
from components.internal_knowledge.schemas.information import Information
from components.internal_knowledge.schemas.source_uri import SourceScheme, SourceURI
from components.internal_knowledge.utils import generate_info_id
from infra.observability import get_current_trace_id


@MemoryOperationRegistry.register("store_note")
async def handle_store_note(
    ctx: MemoryOpContext, session_id: str, topic: str, summary: str, content: str
) -> str:
    storage = ctx.pool.get(session_id)
    clean_topic = topic.strip() or "runtime_note"
    clean_summary = summary.strip() or content[:60].replace("\n", " ").strip()
    uri = SourceURI(
        scheme=SourceScheme.CHAT,
        location=f"runtime/{ctx.pool.sanitize_id(session_id)}",
        anchor=clean_topic,
    )
    info_id = generate_info_id(uri, slice_identity=clean_topic, fallback_content=content)
    enriched = (
        f"<!-- summary: {clean_summary} -->\n{content}"
        if clean_summary and clean_summary not in content[:200]
        else content
    )
    info = Information(
        info_id=info_id,
        information=enriched,
        cognizer_id="working_memory_agent",
        topic=clean_topic,
        source=uri,
    )
    await storage.save_informations([info], trace_id=get_current_trace_id() or session_id)
    return (
        f"[MemoryRef: {info_id}] 主题: {clean_topic} | 摘要: {clean_summary} "
        f"（原文 {len(content)} 字符已无损落盘，可通过 memory__read_refs(['{info_id}']) 读取全文）"
    )
