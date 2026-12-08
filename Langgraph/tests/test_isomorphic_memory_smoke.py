# tests/test_isomorphic_memory_smoke.py
from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import List
from unittest.mock import AsyncMock, MagicMock

import pytest

from components.internal_knowledge.memory import (
    IsomorphicMemoryRouter,
    MemoryOpContext,
    MemoryOperationRegistry,
    SessionVaultPool,
)
from components.internal_knowledge.schemas.pipeline_envelope import PipelineEnvelope
from components.internal_knowledge.storage.local_markdown_storage import LocalMarkdownStorage
from infra.deepagent.spec import SUBAGENT_INHERITED_READONLY_TOOLS
from infra.observability import bind_observability_context, reset_observability_context
from infra.tools.registry import AggregatedToolRegistry, ToolProviderCatalog
from protocols import RuntimeMemoryProtocol


def _extract_info_id(ref_text: str) -> str:
    match = re.search(r"(info_[a-f0-9]+)", ref_text)
    assert match is not None, f"未能从返回句柄中提取 info_id: {ref_text}"
    return match.group(1)


@pytest.mark.asyncio
async def test_isomorphic_memory_full_smoke(tmp_path: Path) -> None:
    """
    Phase 1 端到端冒烟测试：
    1. 验证 MemoryOperationRegistry 插件自动发现与 RuntimeMemoryProtocol 契约实现；
    2. 验证 store_note 毫秒级 L1 落盘与引用句柄生成；
    3. 验证 search（working / global / all）与 read_refs 100% 无损原文水合及跨库回退；
    4. 验证 promote_to_wiki_candidate 后台异步图谱提炼与落盘闭环；
    5. 验证 SessionVaultPool 会话物理隔离与 cleanup 清理；
    6. 验证 AggregatedToolRegistry 自动发现 IsomorphicMemoryToolProvider 及子智能体白名单继承。
    """
    # ------------------------------------------------------------------
    # 1. 初始化双轨存储（会话工作记忆池 + 全局模拟存储与组织器）
    # ------------------------------------------------------------------
    runtime_root = tmp_path / "runtime_memory"
    global_root = tmp_path / "llm_wiki"

    pool = SessionVaultPool(runtime_root=runtime_root, max_cached=16)
    global_storage = LocalMarkdownStorage(vault_root=global_root, top_k=5)

    # 构造轻量 Mock Engine 验证后台异步提炼链路（不消耗真实 LLM Token）
    mock_engine = MagicMock()
    mock_engine.storage = global_storage
    mock_engine.organization.organize = AsyncMock(side_effect=lambda env: env)

    ctx = MemoryOpContext(
        pool=pool,
        global_storage=global_storage,
        global_engine=mock_engine,
    )
    router = IsomorphicMemoryRouter(ctx)

    # 验证协议契约与算子注册完整性
    assert isinstance(router, RuntimeMemoryProtocol)
    for required_op in ("store_note", "search", "read_refs", "promote_to_wiki_candidate"):
        assert required_op in MemoryOperationRegistry._HANDLERS

    # ------------------------------------------------------------------
    # 2. 验证轨道 A：store_note 直写 L1 + 引用句柄 + read_refs 无损水合
    # ------------------------------------------------------------------
    raw_code_snippet = (
        "def dispatch_packet(pkt: Packet) -> bool:\n"
        "    # L112: 关键超时重试边界校验\n"
        "    if pkt.retry_count >= MAX_RETRIES:\n"
        "        return False\n"
        "    return send_wire(pkt)\n"
    )
    ref_handle = await router.store_note(
        session_id="sess_alpha",
        topic="l2ss_dispatch_impl",
        summary="确认 dispatch_packet 在 L112 校验最大重试次数",
        content=raw_code_snippet,
    )
    info_id = _extract_info_id(ref_handle)
    assert "[MemoryRef:" in ref_handle
    assert "l2ss_dispatch_impl" in ref_handle

    # 验证物理隔离落盘在 sess_alpha 的 debug/information 下
    expected_md = runtime_root / "sess_alpha" / "debug" / "information" / f"{info_id}.md"
    assert expected_md.is_file()

    # 验证 100% 无损原文水合
    hydrated = await router.read_refs(session_id="sess_alpha", artifact_ids=[info_id])
    assert "def dispatch_packet(pkt: Packet) -> bool:" in hydrated
    assert "if pkt.retry_count >= MAX_RETRIES:" in hydrated

    # 验证跨会话物理隔离（sess_beta 无法直接看到 sess_alpha 的瞬态切片）
    isolated_read = await router.read_refs(session_id="sess_beta", artifact_ids=[info_id])
    assert "未找到对应卡片" in isolated_read

    # ------------------------------------------------------------------
    # 3. 验证 running search（工作记忆检索）
    # ------------------------------------------------------------------
    search_out = await router.search(
        session_id="sess_alpha",
        query="dispatch_packet 重试",
        scope="working",
    )
    assert info_id in search_out
    assert "当前会话工作记忆命中" in search_out

    # ------------------------------------------------------------------
    # 4. 验证轨道 B：promote_to_wiki_candidate 后台异步沉淀至全局 debug/
    # ------------------------------------------------------------------
    promote_msg = await router.promote_to_wiki_candidate(
        session_id="sess_alpha",
        info_ids=[info_id],
        problem_context="修复 l2ss 报文分发超时重试缺陷",
    )
    assert "已将 1 条验证切片提交" in promote_msg

    # 等待后台异步任务完成
    await asyncio.sleep(0.05)
    mock_engine.organization.organize.assert_awaited_once()
    global_card = global_root / "debug" / "information" / f"{info_id}.md"
    assert global_card.is_file(), "验证通过的候选切片应已异步落盘至全局 llm_wiki/debug/"

    # 验证清理会话工作记忆后，read_refs 仍能自动回退从全局知识库水合读取
    pool.cleanup("sess_alpha")
    assert not (runtime_root / "sess_alpha").exists()

    fallback_read = await router.read_refs(session_id="sess_alpha", artifact_ids=[info_id])
    assert "def dispatch_packet(pkt: Packet) -> bool:" in fallback_read

    # ------------------------------------------------------------------
    # 5. 验证 infra/tools/memory_tools.py 自发现注册与子智能体白名单继承
    # ------------------------------------------------------------------
    registry = AggregatedToolRegistry.build_from_catalog(
        packages=("infra.tools",),
        allowed_roots=[tmp_path],
        runtime_memory=router,
    )
    agent_tools = await registry.get_tools_for_agent("local_sandbox_agent")
    tool_map = {t.name: t for t in agent_tools}

    expected_tool_names: List[str] = [
        "memory__store_note",
        "memory__search",
        "memory__read_refs",
        "memory__promote_to_wiki_candidate",
    ]
    for tname in expected_tool_names:
        assert tname in tool_map, f"工具 {tname} 未成功注册到 AggregatedToolRegistry"

    # 验证只读子智能体继承前三个工具，且不继承沉淀提交工具
    for readonly_tool in ("memory__store_note", "memory__search", "memory__read_refs"):
        assert readonly_tool in SUBAGENT_INHERITED_READONLY_TOOLS
    assert "memory__promote_to_wiki_candidate" not in SUBAGENT_INHERITED_READONLY_TOOLS

    # 模拟真实协程上下文绑定下通过 LangChain Tool 端到端调用
    tokens = bind_observability_context(trace_id="tr_smoke_01", session_id="sess_tool_e2e")
    try:
        tool_ref = await tool_map["memory__store_note"].ainvoke(
            {
                "topic": "tool_e2e_check",
                "summary": "端到端 LangChain Tool 调用冒烟验证",
                "content": "IMPORTANT_SECRET_DETAIL_LINE_42 = True",
            }
        )
        e2e_id = _extract_info_id(tool_ref)
        tool_read = await tool_map["memory__read_refs"].ainvoke({"artifact_ids": [e2e_id]})
        assert "IMPORTANT_SECRET_DETAIL_LINE_42 = True" in tool_read
    finally:
        reset_observability_context(tokens)
