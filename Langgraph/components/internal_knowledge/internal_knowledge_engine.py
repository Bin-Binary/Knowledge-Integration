# /components/internal_knowledge/internal_knowledge_engine.py
"""InternalKnowledgeEngine 统一门面：采集->评估->抽取->落盘路由，并代理查询/生产/运维三域能力。"""
from __future__ import annotations

import inspect
import logging
from typing import Any, Dict, List, Literal, Optional, Sequence
from uuid import uuid4

from components.internal_knowledge.acquisition.registry import AcquisitionPluginRegistry
from components.internal_knowledge.activation.models import ActivationResult
from components.internal_knowledge.activation.prefix_compiler import PrefixCompiler
from components.internal_knowledge.config import FrameKnowledgeConfig, load_frame_knowledge_config, resolve_repo_relative_path
from components.internal_knowledge.organization.registry import OrgStage, OrganizationPluginRegistry
from components.internal_knowledge.schemas.frame import DeletePolicy, FrameDefinition, HealthReport
from components.internal_knowledge.schemas.information import Information
from components.internal_knowledge.schemas.pipeline_envelope import PipelineEnvelope, StorageReceipt
from components.internal_knowledge.schemas.source_uri import SourceScheme, SourceURI
from components.internal_knowledge.storage.frame_vault_storage import FrameVaultStorage
from components.internal_knowledge.storage.vault_query import FrameTopologyView
from components.internal_knowledge.utils import generate_info_id
from protocols.llm import StructuredLLMProtocol

logger = logging.getLogger(__name__)

ORGANIZATION_PACKAGE = "components.internal_knowledge.organization.plugins"
MANUAL_INFO_LOCATION = "internal-knowledge/manual"
MANUAL_INFO_TOPIC = "manual_frame_creation"


class InternalKnowledgeEngine:
    """域内知识引擎统一门面：实现 FrameKnowledgeProtocol 的查询 / 生产 / 运维能力"""

    def __init__(
        self,
        llm_client: StructuredLLMProtocol,
        storage: Optional[FrameVaultStorage] = None,
        config: Optional[FrameKnowledgeConfig] = None,
        config_path: Optional[str] = None,
        embedding_client: Optional[Any] = None,
        workspace_root: Optional[str] = None,
    ) -> None:
        self._config = config or load_frame_knowledge_config(config_path)
        self._storage = storage or FrameVaultStorage(resolve_repo_relative_path(self._config.storage.vault_root))
        self._compiler = PrefixCompiler(self._storage, config=self._config, embedding_client=embedding_client)
        self._organization = self._config.organization
        OrganizationPluginRegistry.discover(ORGANIZATION_PACKAGE)
        deps = self._organization_deps(llm_client)
        self._evaluator = OrganizationPluginRegistry.resolve_single(OrgStage.EVALUATE, shared_deps=deps)
        self._extractor = OrganizationPluginRegistry.resolve_single(OrgStage.EXTRACT, shared_deps=deps)
        self._acquirer = AcquisitionPluginRegistry.build_acquirer(
            shared_deps={"workspace_root": workspace_root or "."},
            max_concurrency=self._organization.max_concurrency,
            handler_timeout_seconds=self._organization.organize_timeout_seconds,
        )

    def _organization_deps(self, llm_client: StructuredLLMProtocol) -> Dict[str, Any]:
        """按 __init__ 签名匹配注入组织阶段共享依赖（阈值全部来自内聚配置）"""
        return {
            "llm_client": llm_client, "min_valid_length": self._organization.min_valid_length,
            "max_input_chars": self._organization.extraction_max_input_chars,
            "timeout_seconds": self._organization.organize_timeout_seconds,
        }

    @property
    def storage(self) -> FrameVaultStorage:
        """暴露底层存储门面（仅供同域桥接器做证据落盘）"""
        return self._storage

    async def ingest_uris(
        self, uris: Sequence[SourceURI], status: Literal["draft", "verified"] = "verified"
    ) -> PipelineEnvelope:
        """串联 acquisition.acquire -> 质量评估 -> 框架抽取 -> create/enrich 自动路由"""
        envelope = PipelineEnvelope(
            trace_id=f"ingest_{uuid4().hex[:12]}", source_locators=list(uris)
        )
        acquired = await self._acquirer.acquire(envelope)
        kept = await self._filter_quality(acquired.raw_infos)
        if kept:
            self._storage.save_informations(kept)
        frames = await self._extractor.extract_from_infos(
            kept, self._storage.get_frame_catalog()
        )
        receipts = [self._route_frame(frame, status) for frame in frames]
        return PipelineEnvelope(
            trace_id=acquired.trace_id, source_locators=acquired.source_locators, raw_infos=kept,
            extracted_frames=frames, storage_receipts=receipts,
        )

    async def _filter_quality(self, infos: Sequence[Information]) -> List[Information]:
        """3.1 质量准入：低于阈值的切片静默剔除，评估异常不阻断主链路"""
        kept: List[Information] = []
        for info in infos:
            try:
                result = self._evaluator.evaluate(info)
                score = await result if inspect.isawaitable(result) else result
            except Exception as exc:
                logger.warning("[InternalKnowledgeEngine] 质量评估异常已跳过: %s", exc)
                continue
            if float(score) >= self._organization.quality_threshold:
                kept.append(info)
        return kept

    def _route_frame(
        self, frame: FrameDefinition, status: Literal["draft", "verified"]
    ) -> StorageReceipt:
        """落盘路由：新建成功即返回回执，已存在则原地增量丰富"""
        target = frame.model_copy(update={"status": status})
        try:
            self._storage.create_frame(target)
            return StorageReceipt(backend_type="frame_vault", saved_locations=[target.frame_name])
        except FileExistsError:
            return self._enrich_route(target)

    def _enrich_route(self, frame: FrameDefinition) -> StorageReceipt:
        """已存在框架的增量丰富路径（异常降级为失败回执，不阻断批量落盘）"""
        try:
            self._storage.enrich_frame(
                frame.frame_name,
                new_lex_units=frame.lex_units,
                new_relations=frame.relations,
                new_info_ids=frame.source_info_ids,
            )
            return StorageReceipt(backend_type="frame_vault", saved_locations=[frame.frame_name])
        except Exception as exc:
            logger.warning("[InternalKnowledgeEngine] 增量丰富失败 %s: %s", frame.frame_name, exc)
            return StorageReceipt(backend_type="frame_vault", saved_locations=[], success=False)

    async def extract_and_store(
        self,
        infos: Sequence[Information],
        status: Literal["draft", "verified"] = "verified",
        enrich_existing: bool = True,
    ) -> List[StorageReceipt]:
        """生产侧统一入口：证据切片落盘后提炼框架并按策略新建/丰富（供桥接器与异步晋升复用）"""
        if not infos:
            return []
        self._storage.save_informations(infos)
        frames = await self._extractor.extract_from_infos(infos, self._storage.get_frame_catalog())
        receipts: List[StorageReceipt] = []
        for frame in frames:
            target = frame.model_copy(update={"status": status})
            if enrich_existing:
                receipts.append(self._route_frame(target, status))
                continue
            try:
                self._storage.create_frame(target)
                receipts.append(StorageReceipt(backend_type="frame_vault", saved_locations=[target.frame_name]))
            except FileExistsError:
                receipts.append(StorageReceipt(backend_type="frame_vault", saved_locations=[]))
        return receipts

    async def create_from_prompt(self, instruction: str, status: Literal["draft", "verified"] = "verified") -> FrameDefinition:
        """自然语言建框闭环：生成 -> 补证据切片 -> 落盘（默认级联懒加载原生父框架）"""
        frame = await self._extractor.create_from_prompt(
            instruction, self._storage.get_frame_catalog(), status
        )
        info_id = self.save_information(MANUAL_INFO_TOPIC, instruction)
        frame = frame.model_copy(update={"source_info_ids": [info_id, *frame.source_info_ids]})
        self._storage.create_frame(frame)
        return frame

    def save_information(
        self, topic: str, content: str, cognizer_id: Optional[str] = None
    ) -> str:
        """把原始证据落盘为 Information 卡片并返回确定性 info_id"""
        info_id = generate_info_id(
            SourceURI(scheme=SourceScheme.CHAT, location=MANUAL_INFO_LOCATION, anchor=f"turn:{uuid4().hex}"),
            slice_identity=topic,
        )
        info = Information(
            info_id=info_id,
            information=content,
            topic=topic or None,
            cognizer_id=cognizer_id,
        )
        self._storage.save_informations([info])
        return info_id

    def promote_frame(self, frame_name: str) -> FrameDefinition:
        """验真通过：草稿框架升级为 verified，正式进入生产分类词典"""
        return self._storage.update_frame_status(frame_name, "verified")

    def activate_prefix(self, query: str, *, include_draft: bool = False) -> ActivationResult:
        """代理三槽位激活流水线：唤醒框架并编译静态认知前缀"""
        return self._compiler.activate_prefix(query, include_draft=include_draft)

    def load_contents(self, info_ids: Sequence[str]) -> str:
        """代理 Q2 二阶水合：按主键读取原文切片正文"""
        return self._storage.load_contents(info_ids)

    def inspect_frame(self, frame_name: str) -> FrameTopologyView:
        """代理 Q3 拓扑探索：返回目标框架定义与上下游关系"""
        return self._storage.inspect_frame(frame_name)

    def search_catalog(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        """代理 Q4 注册表检索：仅返回轻量目录摘要条目"""
        entries = self._storage.search_catalog(keyword=query or None, include_draft=False)
        return entries[:top_k]

    def enrich_frame(
        self,
        frame_name: str,
        new_lex_units: Sequence[str] = (),
        new_info_ids: Sequence[str] = (),
    ) -> FrameDefinition:
        """代理 U1 原地增量丰富：扩充激活词元与证据指针"""
        return self._storage.enrich_frame(
            frame_name, new_lex_units=new_lex_units, new_info_ids=new_info_ids
        )

    def delete_frame(self, frame_name: str, cascade: bool = False) -> List[str]:
        """代理删除事务：cascade=True 时级联清理孤儿出边"""
        policy = DeletePolicy.CASCADE if cascade else DeletePolicy.RESTRICT
        return self._storage.delete_frame(frame_name, policy=policy)

    def verify_integrity(self, auto_heal_seeds: bool = True) -> HealthReport:
        """代理全库完整性自愈校验"""
        return self._storage.verify_integrity(auto_heal_seeds=auto_heal_seeds)