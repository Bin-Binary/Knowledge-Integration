# /components/internal_knowledge/protocols.py
"""域内知识库构建协议层（依赖倒置 DIP）。

框架语义驱动的新架构仅保留三阶段（Creation Phase）：
    1. 【采集】SourceURI ➔ Information（离散原文切片，保留原始符号）。
    2. 【抽取】Information + frame_index 目录 ➔ FrameDefinition（语义框架，防重对齐）。
    3. 【存储】FrameDefinition ➔ frames/<FrameName>.json 事实源 + 派生只读 frame_index.json。

本层仅约束业务接口与数据流转契约，与具体采集工具、抽取算子及持久化介质完全隔离。
"""
from typing import Any, Dict, List, Protocol, Sequence, Tuple, runtime_checkable

from components.internal_knowledge.schemas.frame import FrameDefinition
from components.internal_knowledge.schemas.information import Information
from components.internal_knowledge.schemas.instance import InstanceRecord
from components.internal_knowledge.schemas.pipeline_envelope import PipelineEnvelope


@runtime_checkable
class KnowledgeAcquisitionProtocol(Protocol):
    """1.【采集】环节：按源协议路由切片策略，将异构数据洗成标准 Information 并追加 raw_infos"""

    async def acquire(self, envelope: PipelineEnvelope) -> PipelineEnvelope:
        """截取原子信息片段写入信封。"""
        ...


@runtime_checkable
class FrameExtractionProtocol(Protocol):
    """2.【抽取】环节：以 frame_index 目录做防重对齐，把 raw_infos 归并为框架并追加 extracted_frames"""

    async def extract(self, envelope: PipelineEnvelope) -> PipelineEnvelope:
        """产出 FrameDefinition 集合写入信封。"""
        ...


@runtime_checkable
class FrameVaultStorageProtocol(Protocol):
    """3.【存储】环节：双层归档存储（信息切片层 + 框架事实源层 + 派生注册表）"""

    def save_informations(self, infos: Sequence[Information]) -> List[str]:
        """幂等写入离散原文切片，返回落盘路径列表。"""
        ...

    def load_informations(self, info_ids: Sequence[str]) -> List[Information]:
        """按主键批量水合原文切片。"""
        ...

    def search_informations(self, query: str, top_k: int) -> List[str]:
        """原文切片检索，返回命中的 info_id 列表。"""
        ...

    def save_instances(self, source_info_id: str, records: Sequence[InstanceRecord]) -> str:
        """整份原子重写实例层（唯一逐字事实源），返回落盘路径。"""
        ...

    def load_instances(self, source_info_id: str) -> List[InstanceRecord]:
        """按文件主键水合实例逐字行（缺失返回空列表）。"""
        ...

    def land_draft_instances(
        self, source_info_id: str, lines: Sequence[Tuple[int, str]], merge: bool = True
    ) -> int:
        """清洗后逐字行落盘为实例草稿（`anno_id` 确定性派生，`merge` 时幂等增量），返回新增条数。"""
        ...

    def land_distilled_instances(
        self, source_info_id: str, body: str, units: Sequence[Any], merge: bool = True
    ) -> int:
        """蒸馏单元 + 清洗后语料正文 ➔ 实例草稿（逐字行从正文水合，模板只供调度）。"""
        ...

    def rebuild_projections(self) -> Any:
        """全量重建三层投影（场景层指针 / 链接层代表样本 / 反向索引），幂等可重复执行。"""
        ...

    def land_corpus(
        self,
        corpus_path: str,
        *,
        source_info_id: str = "",
        min_log_freq: int = 1,
        merge: bool = True,
    ) -> Dict[str, Any]:
        """清洗后语料文件 ➔ 蒸馏 ➔ 逐字落盘（阶段一），返回建模调度清单。"""
        ...

    def backfill_instances(self) -> Dict[str, Any]:
        """按链接层路由表确定性回填草稿实例（阶段三），幂等可重复执行。"""
        ...
    def create_frame(self, frame: FrameDefinition, cascade_seed: bool = True) -> FrameDefinition:
        """新建框架事实源（已存在则抛 FileExistsError）。"""
        ...

    def get_frame_catalog(self) -> str:
        """返回轻量文本目录，供抽取阶段防重对齐。"""
        ...


@runtime_checkable
class InternalKnowledgeEngineProtocol(Protocol):
    """域内知识库聚合协议：对外屏蔽 采集 -> 抽取 -> 存储 三阶段细节"""

    async def execute(self, envelope: PipelineEnvelope) -> PipelineEnvelope:
        """执行完整的域内知识库建设回路，返回最终状态的信封。"""
        ...