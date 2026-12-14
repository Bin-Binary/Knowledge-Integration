# /infra/tools/memory_tools.py
from __future__ import annotations

import logging
from typing import List, Optional, Sequence

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field

from infra.observability import (
    emit_component_status,
    get_current_session_id,
    get_current_tenant_id,
    get_current_trace_id,
    get_current_user_id,
)
from infra.tools.registry import ToolProviderCatalog
from protocols import MemorySearchScope, RuntimeMemoryProtocol

logger = logging.getLogger(__name__)


class _StoreNoteInput(BaseModel):
    topic: str = Field(
        description="记忆主题或模块标识（建议全英文蛇形命名，如 'l2ss_dispatch_flow' 或 'frontmatter_schema'）"
    )
    summary: str = Field(
        description="60字以内的高密度核心结论与位置锚点摘要（将留在主上下文中作为引用索引）"
    )
    content: str = Field(
        description="需要完整保留的原始源码片段、契约规则、调研明细或长文本内容（将 100% 无损落盘）"
    )


class _SearchMemoryInput(BaseModel):
    query: str = Field(description="检索关键词或自然语言问题描述")
    scope: MemorySearchScope = Field(
        default="all",
        description="检索范围：'working' 仅查当前会话已沉淀的工作记忆；'global' 仅查全局长期知识库；'all' 联合检索",
    )
    top_k: int = Field(default=6, ge=1, le=20, description="返回的最相关记忆条目数量上限")


class _ReadMemoryRefsInput(BaseModel):
    artifact_ids: List[str] = Field(
        description="要读取原文的记忆或知识卡片 ID 列表（如 ['info_a1b2c3d4', 'ont_xxx']）"
    )


class _StoreUserFactInput(BaseModel):
    fact: str = Field(
        description="关于当前用户的确定性长期事实（如偏好、身份、长期约束），不要存任务过程细节或一次性状态"
    )
    fact_key: str = Field(
        default="",
        description="事实的稳定键（如 'preferred_language'）：同一键重复提交以最新事实为准折叠，留空则按内容哈希独立成条"
    )


class _PromoteCandidateInput(BaseModel):
    info_ids: List[str] = Field(
        description="经过验证具备长期复用价值的运行期工作记忆 ID 列表（如 ['info_a1b2c3d4']）"
    )
    problem_context: str = Field(
        description="该组记忆所解决的核心业务问题或技术场景描述（用于驱动后台知识图谱提炼）"
    )


@ToolProviderCatalog.register_provider(
    provider_id="isomorphic_memory_tools",
    priority=15,
)
class IsomorphicMemoryToolProvider:
    """同构记忆引擎运行时工具提供者（零反向依赖，通过 RuntimeMemoryProtocol 桥接知识库内核）"""

    def __init__(
        self,
        runtime_memory: Optional[RuntimeMemoryProtocol] = None,
        memory_allowed_agents: Optional[Sequence[str]] = None,
    ) -> None:
        self._memory = runtime_memory
        self._allowed_agents = (
            set(memory_allowed_agents) if memory_allowed_agents is not None else None
        )

    @staticmethod
    def _resolve_session_id() -> str:
        return get_current_session_id() or get_current_trace_id() or "default_session"

    async def _store_note(self, topic: str, summary: str, content: str) -> str:
        if self._memory is None:
            return "[MEMORY_DISABLED] 运行时工作记忆后端未装配。"
        if not content or not content.strip():
            return "参数错误: content 不能为空"

        session_id = self._resolve_session_id()
        ref_handle = await self._memory.store_note(
            session_id=session_id,
            topic=topic.strip() or "general_note",
            summary=summary.strip(),
            content=content,
        )
        emit_component_status(
            f"🧠 **[工作记忆落盘]** {ref_handle}\n",
            phase="memory_store",
        )
        return ref_handle

    async def _search(
        self,
        query: str,
        scope: MemorySearchScope = "all",
        top_k: int = 6,
    ) -> str:
        if self._memory is None:
            return "[MEMORY_DISABLED] 运行时工作记忆后端未装配。"
        if not query or not query.strip():
            return "参数错误: query 不能为空"

        session_id = self._resolve_session_id()
        return await self._memory.search(
            session_id=session_id,
            query=query.strip(),
            scope=scope,
            top_k=top_k,
        )

    async def _read_refs(self, artifact_ids: List[str]) -> str:
        if self._memory is None:
            return "[MEMORY_DISABLED] 运行时工作记忆后端未装配。"
        if not artifact_ids:
            return "参数错误: artifact_ids 列表不能为空"

        session_id = self._resolve_session_id()
        return await self._memory.read_refs(
            session_id=session_id,
            artifact_ids=artifact_ids,
        )

    async def _store_user_fact(self, fact: str, fact_key: str = "") -> str:
        if self._memory is None:
            return "[MEMORY_DISABLED] 运行时工作记忆后端未装配。"
        if not fact or not fact.strip():
            return "参数错误: fact 不能为空"
        user_id = (get_current_user_id() or "").strip()
        if not user_id:
            return "[L3_DISABLED] 当前请求未携带 user_id，用户级记忆写入已自动关闭。"

        tenant_id = (get_current_tenant_id() or "default").strip() or "default"
        receipt = await self._memory.store_user_fact(
            tenant_id=tenant_id,
            user_id=user_id,
            fact=fact.strip(),
            fact_key=(fact_key or "").strip() or None,
        )
        emit_component_status(
            f"👤 **[用户级记忆]** {receipt}\n",
            phase="memory_user_fact",
        )
        return receipt

    async def _promote_candidate(self, info_ids: List[str], problem_context: str) -> str:
        if self._memory is None:
            return "[MEMORY_DISABLED] 运行时工作记忆后端未装配。"
        if not info_ids:
            return "参数错误: info_ids 列表不能为空"

        session_id = self._resolve_session_id()
        receipt = await self._memory.promote_to_wiki_candidate(
            session_id=session_id,
            info_ids=info_ids,
            problem_context=problem_context.strip(),
        )
        emit_component_status(
            f"🌱 **[候选知识沉淀]** 已提交 {len(info_ids)} 条验证切片进入异步知识提炼队列\n",
            phase="memory_promote",
        )
        return receipt

    def get_tools_for_agent(self, agent_name: str) -> List[BaseTool]:
        if self._memory is None:
            return []
        if self._allowed_agents is not None and agent_name not in self._allowed_agents:
            return []

        return [
            StructuredTool.from_function(
                coroutine=self._store_note,
                name="memory__store_note",
                description=(
                    "【运行时工作记忆落盘（毫秒级引用化瘦身）】当你读取到超过 500 字的源码原文、Schema 契约或调研明细时，"
                    "立即调用此工具将完整原文 100% 无损写入工作记忆体，仅向当前上下文返回轻量的 `info_xxx` 引用句柄与一句话摘要，"
                    "避免长文本撑爆主/子智能体上下文导致推理变慢或重复读文件。"
                ),
                args_schema=_StoreNoteInput,
            ),
            StructuredTool.from_function(
                coroutine=self._search,
                name="memory__search",
                description=(
                    "【同构记忆检索】检索当前会话已沉淀的工作记忆（scope='working'）或全局长期知识库（scope='global'），"
                    "先查记忆再决定是否读磁盘文件，避免重复扫描。"
                ),
                args_schema=_SearchMemoryInput,
            ),
            StructuredTool.from_function(
                coroutine=self._read_refs,
                name="memory__read_refs",
                description=(
                    "【按引用读取 100% 无损原文】根据上游传递或检索命中的逻辑 ID 列表（如 ['info_xxx', 'ont_xxx']），"
                    "一次性水合加载完整原始文本内容，用于精准修改代码或撰写高保真文档。"
                ),
                args_schema=_ReadMemoryRefsInput,
            ),
            StructuredTool.from_function(
                coroutine=self._store_user_fact,
                name="memory__store_user_fact",
                description=(
                    "【跨会话用户级事实写入（L3）】当用户在对话中明确表达长期有效的偏好、身份信息或约束（如语言偏好、"
                    "输出格式要求、长期项目背景）时调用；写入按 (tenant_id, user_id) 复合身份键归并，"
                    "同一 fact_key 重复提交以最新事实为准，不会污染当前会话工作记忆。"
                ),
                args_schema=_StoreUserFactInput,
            ),
            StructuredTool.from_function(
                coroutine=self._promote_candidate,
                name="memory__promote_to_wiki_candidate",
                description=(
                    "【知识候选闭环沉淀】仅在任务已通过真实执行验证且确认某组 `info_xxx` 切片具备长期复用价值时调用，"
                    "将其异步送入全局知识库候选区提炼结构化概念与关系图谱。"
                ),
                args_schema=_PromoteCandidateInput,
            ),
        ]
