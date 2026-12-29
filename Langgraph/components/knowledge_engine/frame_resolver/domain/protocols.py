from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Dict, List, Optional, Protocol, runtime_checkable

from .models import (
    FrameObj,
    InstanceRecord,
    RoleExtraction,
    TaskSkeleton,
    IncomingFrameRelation
)

# ==================== 1. 仓储读写分离 SPI ====================

@runtime_checkable
class FrameProvider(Protocol):
    """
    旁路只读协议（供 Pre-Build 与 Build 阶段使用）：
    提供内存态 O(1) 框架定义与 LU 倒排路由查询
    """
    def get_frame(self, frame_name: str) -> Optional[FrameObj]:
        """根据 frame_name 读取框架完整定义"""
        ...

    def get_candidate_frames(self, canonical_lu: str) -> List[str]:
        """查询内存 LU 倒排索引，返回候选 frame_name 列表"""
        ...

    def list_all_frame_names(self) -> List[str]:
        """返回全量活跃框架名称（供分支 C 挂载拓扑关系时参考）"""
        ...

    def get_incoming_relations(self, frame_name: str) -> List[IncomingFrameRelation]: 
        """返回框架间的反向镜像关系边"""
        ...


@runtime_checkable
class FrameUpdater(Protocol):
    """
    旁路写更新协议（供 Build 与 Post-Build 阶段使用）：
    负责新帧落盘热更新、词元绑定追加及异步命中计数晋升
    """
    def save_new_frame(self, frame: FrameObj) -> None:
        """分支 B / C：持久化新帧文件并内存锁热更新双索引"""
        ...

    def bind_lu_to_frame(self, frame_name: str, canonical_lu: str) -> None:
        """阶段 3：原子追加新词元至目标帧 lex_units 并同步刷新内存倒排索引"""
        ...

    def enqueue_hit(self, frame_name: str) -> None:
        """阶段 3：异步入队累加 hit_count、刷新活跃时间，达标自动从 auto_learned 转正为 verified"""
        ...


@runtime_checkable
class InstanceWriter(Protocol):
    """
    实例图谱写协议（专供二阶段提交使用）：
    Append-Only 写入最终抽取的图谱实例记录
    """
    def append(self, record: InstanceRecord) -> None:
        """原子追加落盘单条 InstanceRecord"""
        ...

@runtime_checkable
class InstanceReader(Protocol):
    """
    对标写侧的 InstanceWriter
    实例图谱只读协议（专供读侧 InstanceRetriever 使用）：
    按框架名分页或过滤检索历史已提交的 InstanceRecord
    """
    def query_by_frame(
        self,
        frame_name: str,
        entity_filter: Optional[str] = None,
        limit: int = 10,
    ) -> List[InstanceRecord]:
        """
        检索指定框架下的历史实例（按时间倒序返回最近 limit 条）：
        - entity_filter: 可选，精确匹配 roles 中任意槽位的 resolved_entity
        """
        ...

# ==================== 2. Pre-Build 阶段细分能力 SPI ====================

@runtime_checkable
class SkeletonNoiseGate(Protocol):
    """
    前置噪音门禁协议（供 Pre-Build 阶段可选挂载）：
    在进入大模型推理前过滤无意义的残句碎片或高频垃圾词，节约 Token 并防止本体污染
    """
    def allow_skeleton(self, text_raw: str, candidate_lu: str, candidate_frames: List[str]) -> bool:
        """返回 True 表示放行入队；False 表示作为噪音拦截"""
        ...

# ==================== 3. Build 阶段（四分支决策）细分能力 SPI ====================

class MatchDecisionType(str, Enum):
    MATCHED = "matched"          # 严丝合缝匹配某现有候选帧
    FISSION_REQUIRED = "fission" # 候选帧存在，但触发裂变铁律（前提/体貌/核心焦点冲突）

@dataclass
class MatchJudgeResult:
    """语义消歧判别结果"""
    decision: MatchDecisionType
    matched_frame_name: Optional[str] = None
    conflict_reason: str = ""


@runtime_checkable
class FrameMatchJudge(Protocol):
    """
    AI 判别协议（专供 Build 阶段分支 A 使用）：
    结合完整语境、句法搭配、核心论元语义类型与 Core FE 定义，判定命中哪个候选帧或触发裂变
    """
    async def judge_match(
        self,
        skeleton: TaskSkeleton,
        candidate_frames: List[FrameObj],
    ) -> MatchJudgeResult:
        ...


@runtime_checkable
class FrameCreator(Protocol):
    """
    AI 生成协议（专供 Build 阶段分支 B 裂变建帧 & 分支 C 冷启动自主建帧使用）：
    若判定当前触发词纯属无意义噪音，返回 None 触发丢弃熔断
    """
    async def create_fission_frame(
        self,
        skeleton: TaskSkeleton,
        conflicted_frames: List[FrameObj],
        conflict_reason: str,
        existing_frame_names: List[str],
    ) -> Optional[FrameObj]:
        """分支 B：遵循裂变铁律生成子帧并挂接关系边"""
        ...

    async def create_cold_start_frame(
        self,
        skeleton: TaskSkeleton,
        existing_frame_names: List[str],
    ) -> Optional[FrameObj]:
        """分支 C：无候选帧覆盖时（可内部挂载检索器）归纳背景场景、Core/Peripheral FE 与继承关系"""
        ...

# ==================== 4. Post-Build 阶段（二阶段加载）细分能力 SPI ====================

@runtime_checkable
class RoleExtractor(Protocol):
    """
    AI 抽取协议（专供 Post-Build 阶段使用）：
    对照锁定 Frame 的 Core/Peripheral FE 定义，结合 prev_sentences 完成显性跨度抽取与共指还原
    """
    async def extract_roles(
        self,
        skeleton: TaskSkeleton,
        locked_frame: FrameObj,
    ) -> Dict[str, RoleExtraction]:
        ...
