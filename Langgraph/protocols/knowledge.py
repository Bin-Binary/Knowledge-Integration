# /protocols/knowledge.py
"""知识底座对外协议：屏蔽 InternalKnowledgeEngine 具体实现，供工具层与规划层依赖注入。"""
from __future__ import annotations

from typing import Any, List, Literal, Protocol, Sequence, runtime_checkable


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
        uris: Sequence[str],
        status: Literal["draft", "verified"] = "verified",
    ) -> Any:
        """采集外部 URI 并提炼落盘为框架"""
        ...

    def enrich_frame(
        self,
        frame_name: str,
        new_lex_units: Sequence[str] = (),
        new_info_ids: Sequence[str] = (),
    ) -> Any:
        """原地增量扩充框架词元与证据"""
        ...

    def delete_frame(self, frame_name: str, cascade: bool = False) -> Any:
        """删除框架（可选级联清理孤儿出边）"""
        ...

    def verify_integrity(self, auto_heal_seeds: bool = True) -> Any:
        """全库完整性自愈校验"""
        ...