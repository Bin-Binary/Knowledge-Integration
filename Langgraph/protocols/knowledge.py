# /protocols/knowledge.py
"""知识底座对外协议：屏蔽 InternalKnowledgeEngine 具体实现，供工具层与规划层依赖注入。"""
from __future__ import annotations

from typing import Any, List, Literal, Optional, Protocol, Sequence, runtime_checkable


@runtime_checkable
class FrameKnowledgeProtocol(Protocol):
    """框架知识底座统一门面协议（查询 / 生产 / 运维 三域能力）"""

    def activate_prefix(
        self,
        query: str,
        *,
        include_draft: bool = False,
        max_frames: int = 3,
    ) -> Any:
        """按查询唤醒框架并编译静态前缀（未命中返回未激活结果）"""
        ...

    def load_contents(self, info_ids: Sequence[str]) -> str:
        """按需二阶水合原文切片正文"""
        ...

    def inspect_frame(self, frame_name: str) -> Any:
        """查询单个框架完整定义与拓扑关系"""
        ...

    def search_catalog(self, query: str, top_k: int = 5) -> List[Any]:
        """检索框架目录（仅返回轻量索引条目）"""
        ...

    async def create_from_prompt(
        self,
        instruction: str,
        status: Literal["draft", "verified"] = "verified",
    ) -> Any:
        """自然语言建框并落盘"""
        ...

    async def ingest_uris(
        self,
        uris: Sequence[Any],
        status: Literal["draft", "verified"] = "verified",
    ) -> Any:
        """采集外部 URI 并提炼落盘为框架"""
        ...

    async def ingest_texts(
        self,
        text: str,
        *,
        source: str = "direct/manual_text",
        topic: Optional[str] = None,
        status: Literal["draft", "verified"] = "verified",
        batch_size: int = 8,
    ) -> Any:
        """直通投料：跳过采集协议层，把已就绪纯文本直接提炼落盘为框架"""
        ...

    def enrich_frame(
        self,
        frame_name: str,
        new_lex_units: Sequence[str] = (),
        new_relations: Sequence[Any] = (),
        new_info_ids: Sequence[str] = (),
    ) -> Any:
        """原地增量扩充框架词元、关系边与证据"""
        ...

    def delete_frame(
        self,
        frame_name: str,
        *,
        policy: str = "restrict",
        force_seed: bool = False,
    ) -> Any:
        """删除框架（restrict 阻断 / reparent 继承重挂载 / prune_edges 强制剥离）"""
        ...

    def delete_informations(self, info_ids: Sequence[str]) -> Any:
        """删除原文切片并自动回收领域孤儿框架"""
        ...

    def find_infos_by_uri(self, uri_prefix: str) -> List[str]:
        """按 URI 前缀模糊匹配关联的 info_id 列表"""
        ...

    def export_xml(self, output_dir: str = "") -> Any:
        """全库已验证框架导出为 FrameNet v17 兼容 XML"""
        ...

    def verify_integrity(self, auto_heal_seeds: bool = True) -> Any:
        """全库完整性自愈校验"""
        ...

    # protocols/knowledge.py（追加到 FrameKnowledgeProtocol 中）

    def search_native_seeds(self, query: str, limit: int = 10) -> List[Any]:
        """检索本地 framenet_v17 原生候选框架（仅预览，不落库）"""
        ...

    def import_native_seeds(
        self,
        frame_names: Sequence[str],
        *,
        include_ancestors: bool = True,
    ) -> Any:
        """按框架名列表从 framenet_v17 物化种子框架并落盘（可选递归补全上游依赖）"""
        ...