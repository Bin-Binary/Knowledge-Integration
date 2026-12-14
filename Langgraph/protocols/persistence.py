# /protocols/persistence.py
from typing import Protocol, List, Dict, Any, Literal, Optional, runtime_checkable


@runtime_checkable
class ContextWindowGuardProtocol(Protocol):
    """[子职责 A] 入口上下文窗口治理协议（对接 sliding_window 裁剪与认知记忆召回）"""

    async def prepare_context(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """
        在意图识别前裁剪超长历史消息，并按需注入匹配的长期认知记忆。
        返回值：需合并更新到 MasterAgentState 的字段字典（如 {'messages': ..., 'window_metrics': ...}）。
        """
        ...


@runtime_checkable
class ToolPrunerProtocol(Protocol):
    """[子职责 B] 动态工具集裁剪协议（对接 mcp_pruner，按当前意图或目标筛选可用工具）"""

    async def prune_tools(self, query: str, available_tools: List[Any]) -> List[Any]:
        """根据当前查询语义与令牌预算，返回裁剪后的精简工具子集"""
        ...


@runtime_checkable
class MemoryCommitterProtocol(Protocol):
    """[子职责 C] 出口记忆沉淀协议（对接 persistence 状态持久化与异步认知归纳）"""

    async def commit_turn(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """
        在图执行收尾前沉淀本轮对话状态与认知增量。
        返回值：需合并更新到 MasterAgentState 的字段字典（无状态变更时返回 {}）。
        """
        ...


MemorySearchScope = Literal["working", "global", "all"]


@runtime_checkable
class RuntimeMemoryProtocol(Protocol):
    """[子职责 D] 同构记忆引擎运行时引用工作记忆协议（连接 infra 工具层与 components 知识库内核）"""

    async def store_note(
        self,
        *,
        session_id: str,
        topic: str,
        summary: str,
        content: str,
    ) -> str:
        """毫秒级直写会话级工作记忆（L1），返回轻量引用句柄（如 '[MemoryRef: info_xxx] ...'）"""
        ...

    async def search(
        self,
        *,
        session_id: str,
        query: str,
        scope: MemorySearchScope = "all",
        top_k: int = 6,
    ) -> str:
        """同构检索工作记忆与/或全局知识库，返回命中 ID 与高密单行摘要列表"""
        ...

    async def read_refs(
        self,
        *,
        session_id: str,
        artifact_ids: List[str],
    ) -> str:
        """按逻辑 ID 列表（info_xxx / lbl_xxx / ont_xxx / kb_xxx）100% 无损水合加载完整原文"""
        ...

    async def promote_to_wiki_candidate(
        self,
        *,
        session_id: str,
        info_ids: List[str],
        problem_context: str,
    ) -> str:
        """将已验证有长期价值的运行期记忆切片提交至全局知识库候选沉淀队列（异步后台处理）"""
        ...

    async def store_user_fact(
        self,
        *,
        tenant_id: str,
        user_id: str,
        fact: str,
        fact_key: Optional[str] = None,
    ) -> str:
        """跨会话追加一条用户级事实（L3）：身份键必须由调用方显式传入，禁止从 session_id 推导"""
        ...

