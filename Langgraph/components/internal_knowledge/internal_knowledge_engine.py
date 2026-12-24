"""InternalKnowledgeEngine 统一门面：采集->评估->抽取->落盘路由，并代理查询/生产/运维三域能力。"""
from __future__ import annotations

import hashlib
import inspect
import logging
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Sequence
from uuid import uuid4

from components.internal_knowledge import engine_ops
from components.internal_knowledge.acquisition.direct_source import (
    DEFAULT_CHUNK_CHARS,
    DEFAULT_SOURCE as DIRECT_TEXT_SOURCE,
    build_informations,
    split_text_blocks,
)
from components.internal_knowledge.acquisition.registry import AcquisitionPluginRegistry
from components.internal_knowledge.activation.models import ActivationResult
from components.internal_knowledge.activation.prefix_compiler import PrefixCompiler
from components.internal_knowledge.config import (
    FrameKnowledgeConfig,
    load_frame_knowledge_config,
    resolve_repo_relative_path,
)
from components.internal_knowledge.organization.registry import OrgStage, OrganizationPluginRegistry
from components.internal_knowledge.schemas.frame import (
    DeletePolicy,
    FrameDefinition,
    FrameOutgoingRelation,
    HealthReport,
)
from components.internal_knowledge.schemas.information import Information
from components.internal_knowledge.schemas.instance import InstanceRecord
from components.internal_knowledge.schemas.lex_unit import LexUnitDefinition
from components.internal_knowledge.schemas.pipeline_envelope import PipelineEnvelope, StorageReceipt
from components.internal_knowledge.schemas.source_uri import SourceScheme, SourceURI
from components.internal_knowledge.storage.frame_vault_storage import FrameVaultStorage
from components.internal_knowledge.storage.vault_projection import ProjectionReport
from components.internal_knowledge.storage.vault_query import FrameTopologyView
from components.internal_knowledge.utils import generate_info_id
from protocols.llm import StructuredLLMProtocol

logger = logging.getLogger(__name__)

ORGANIZATION_PACKAGE = "components.internal_knowledge.organization.plugins"
MANUAL_INFO_LOCATION = "internal-knowledge/manual"
MANUAL_INFO_TOPIC = "manual_frame_creation"
DIRECT_TEXT_STEM = "direct_text"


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
        self._storage = storage or FrameVaultStorage(
            resolve_repo_relative_path(self._config.storage.vault_root)
        )
        self._compiler = PrefixCompiler(
            self._storage, config=self._config, embedding_client=embedding_client
        )
        self._organization = self._config.organization
        OrganizationPluginRegistry.discover(ORGANIZATION_PACKAGE)
        deps = self._organization_deps(llm_client)
        self._evaluator = OrganizationPluginRegistry.resolve_single(OrgStage.EVALUATE, shared_deps=deps)
        self._extractor = OrganizationPluginRegistry.resolve_single(OrgStage.EXTRACT, shared_deps=deps)
        self._workspace_root = str(workspace_root or ".")
        self._acquirer = AcquisitionPluginRegistry.build_acquirer(
            shared_deps={"workspace_root": self._workspace_root},
            max_concurrency=self._organization.max_concurrency,
            handler_timeout_seconds=self._organization.organize_timeout_seconds,
        )

    def _organization_deps(self, llm_client: StructuredLLMProtocol) -> Dict[str, Any]:
        return {
            "llm_client": llm_client,
            "min_valid_length": self._organization.min_valid_length,
            "max_input_chars": self._organization.extraction_max_input_chars,
            "timeout_seconds": self._organization.organize_timeout_seconds,
        }

    @property
    def storage(self) -> FrameVaultStorage:
        return self._storage

    async def ingest_uris(
        self, uris: Sequence[SourceURI], status: Literal["draft", "verified"] = "verified"
    ) -> PipelineEnvelope:
        envelope = PipelineEnvelope(trace_id=f"ingest_{uuid4().hex[:12]}", source_locators=list(uris))
        acquired = await self._acquirer.acquire(envelope)
        kept = await self._filter_quality(acquired.raw_infos)
        mapping = self._land_infos_into_instances(kept)
        frames = self._remap_frame_sources(
            await self._extractor.extract_from_infos(
                kept, self._storage.get_frame_catalog()
            ),
            mapping,
        )
        receipts = [self._route_frame(frame, status) for frame in frames]
        return PipelineEnvelope(
            trace_id=acquired.trace_id,
            source_locators=acquired.source_locators,
            raw_infos=kept,
            extracted_frames=frames,
            storage_receipts=receipts,
        )

    async def ingest_texts(
        self,
        text: str,
        *,
        source: str = DIRECT_TEXT_SOURCE,
        topic: Optional[str] = None,
        cognizer_id: Optional[str] = None,
        status: Literal["draft", "verified"] = "verified",
        batch_size: int = 8,
        chunk_chars: int = DEFAULT_CHUNK_CHARS,
    ) -> PipelineEnvelope:
        """直通投料：跳过采集协议层，把已就绪纯文本切块后直接进入 评估->抽取->落盘"""
        blocks = split_text_blocks(text, chunk_chars=chunk_chars)
        if not blocks:
            raise ValueError("直通投料失败：正文为空或未切出任何有效文本块")
        infos = build_informations(blocks, source=source, topic=topic, cognizer_id=cognizer_id)
        digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:8]
        mapping = self._land_infos_into_instances(
            infos, source_id=f"{Path(source).stem or DIRECT_TEXT_STEM}_{digest}"
        )
        kept_infos: List[Information] = []
        extracted: List[FrameDefinition] = []
        receipts: List[StorageReceipt] = []
        step = max(1, int(batch_size))
        for start in range(0, len(infos), step):
            batch = infos[start : start + step]
            kept = await self._filter_quality(batch)
            kept_infos.extend(kept)
            if not kept:
                continue
            frames = self._remap_frame_sources(
                await self._extractor.extract_from_infos(
                    kept, self._storage.get_frame_catalog()
                ),
                mapping,
            )
            extracted.extend(frames)
            receipts.extend(self._route_frame(frame, status) for frame in frames)
        return PipelineEnvelope(
            trace_id=f"direct_{uuid4().hex[:12]}",
            source_locators=[SourceURI(scheme=SourceScheme.FILE, location=source)],
            raw_infos=kept_infos,
            extracted_frames=extracted,
            storage_receipts=receipts,
        )

    async def _filter_quality(self, infos: Sequence[Information]) -> List[Information]:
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

    def _land_infos_into_instances(
        self, infos: Sequence[Information], *, source_id: str = ""
    ) -> Dict[str, str]:
        """采集切片 ➔ 实例层逐字落盘（阶段一），返回 info_id ➔ source_info_id 映射

        实例层是唯一逐字事实源：正文按来源聚合为清洗后语料正文，逐字行由确定性切分产生，
        AI 与蒸馏模板均不参与实例文本生成（I2 铁律）。
        """
        groups: Dict[str, List[Information]] = {}
        for info in infos:
            groups.setdefault(source_id or self._source_id_of(info), []).append(info)
        mapping: Dict[str, str] = {}
        for sid, group in groups.items():
            body = "\n\n".join(item.information for item in group)
            if body.strip():
                self._storage.land_lines(sid, body)
            for item in group:
                mapping[item.info_id] = sid
        return mapping

    @staticmethod
    def _source_id_of(info: Information) -> str:
        """实例主键：优先取来源文件名（文件名即主键），虚拟来源按正文哈希派生稳定主键"""
        location = (info.source.location if info.source else "") or ""
        suffix = Path(location).suffix
        stem = Path(location).stem.strip() if location else ""
        if stem and suffix:
            return stem
        digest = hashlib.sha1(info.information.encode("utf-8")).hexdigest()[:8]
        return f"{stem or DIRECT_TEXT_STEM}_{digest}"

    @staticmethod
    def _remap_frame_sources(
        frames: Sequence[FrameDefinition], mapping: Dict[str, str]
    ) -> List[FrameDefinition]:
        """把框架证据句柄从切片 info_id 重写为实例层 source_info_id（派生只读缓存）"""
        if not mapping:
            return list(frames)
        remapped: List[FrameDefinition] = []
        for frame in frames:
            ids = list(
                dict.fromkeys(
                    mapping.get(info_id, info_id) for info_id in frame.source_info_ids
                )
            )
            remapped.append(frame.model_copy(update={"source_info_ids": ids}))
        return remapped

    def _route_frame(self, frame: FrameDefinition, status: Literal["draft", "verified"]) -> StorageReceipt:
        target = frame.model_copy(update={"status": status})
        try:
            self._storage.create_frame(target)
            return StorageReceipt(backend_type="frame_vault", saved_locations=[target.frame_name])
        except FileExistsError:
            try:
                self._storage.enrich_frame(
                    target.frame_name,
                    new_lex_units=target.lex_units,
                    new_relations=target.relations,
                    new_info_ids=target.source_info_ids,
                )
                return StorageReceipt(backend_type="frame_vault", saved_locations=[target.frame_name])
            except Exception as exc:
                logger.warning("[InternalKnowledgeEngine] 增量丰富失败 %s: %s", target.frame_name, exc)
                return StorageReceipt(backend_type="frame_vault", saved_locations=[], success=False)

    async def extract_and_store(
        self,
        infos: Sequence[Information],
        status: Literal["draft", "verified"] = "verified",
        enrich_existing: bool = True,
    ) -> List[StorageReceipt]:
        if not infos:
            return []
        mapping = self._land_infos_into_instances(infos)
        frames = self._remap_frame_sources(
            await self._extractor.extract_from_infos(
                infos, self._storage.get_frame_catalog()
            ),
            mapping,
        )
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

    async def create_from_prompt(
        self, instruction: str, status: Literal["draft", "verified"] = "verified"
    ) -> FrameDefinition:
        frame = await self._extractor.create_from_prompt(
            instruction, self._storage.get_frame_catalog(), status
        )
        info_id = self.save_information(MANUAL_INFO_TOPIC, instruction)
        frame = frame.model_copy(update={"source_info_ids": [info_id, *frame.source_info_ids]})
        self._storage.create_frame(frame)
        return frame

    def save_information(self, topic: str, content: str, cognizer_id: Optional[str] = None) -> str:
        info_id = generate_info_id(
            SourceURI(scheme=SourceScheme.CHAT, location=MANUAL_INFO_LOCATION, anchor=f"turn:{uuid4().hex}"),
            slice_identity=topic,
        )
        if (content or "").strip():
            self._storage.land_lines(info_id, content)
        return info_id

    def promote_frame(self, frame_name: str) -> FrameDefinition:
        return self._storage.update_frame_status(frame_name, "verified")

    def activate_prefix(self, query: str, *, include_draft: bool = False) -> ActivationResult:
        return self._compiler.activate_prefix(query, include_draft=include_draft)

    def load_contents(self, info_ids: Sequence[str]) -> str:
        return self._storage.load_contents(info_ids)

    def inspect_frame(self, frame_name: str) -> FrameTopologyView:
        return self._storage.inspect_frame(frame_name)

    def list_frames(self, status: Optional[str] = None) -> List[FrameDefinition]:
        """只读枚举框架完整定义，供二阶准入闸门做跨框架收敛校验"""
        return self._storage.list_frames(status)

    def search_catalog(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        return self._storage.search_catalog(keyword=query or None, include_draft=False)[:top_k]

    def enrich_frame(
        self,
        frame_name: str,
        new_lex_units: Sequence[str] = (),
        new_relations: Sequence[FrameOutgoingRelation] = (),
        new_info_ids: Sequence[str] = (),
    ) -> FrameDefinition:
        return self._storage.enrich_frame(
            frame_name,
            new_lex_units=new_lex_units,
            new_relations=new_relations,
            new_info_ids=new_info_ids,
        )

    def delete_frame(
        self, frame_name: str, *, policy: str = "restrict", force_seed: bool = False
    ) -> List[str]:
        return self._storage.delete_frame(frame_name, policy=DeletePolicy(policy), force_seed=force_seed)

    def delete_informations(self, info_ids: Sequence[str]) -> List[str]:
        return self._storage.delete_informations(info_ids)

    def find_infos_by_uri(self, uri_prefix: str) -> List[str]:
        return engine_ops.find_infos_by_uri(self._storage, uri_prefix)

    def export_xml(self, output_dir: str = "") -> Dict[str, Any]:
        return engine_ops.export_vault_xml(self._storage, self._config, output_dir)

    def verify_integrity(self, auto_heal_seeds: bool = True) -> HealthReport:
        return self._storage.verify_integrity(auto_heal_seeds=auto_heal_seeds)

    def search_native_seeds(self, query: str, limit: int = 10) -> List[Dict[str, Any]]:
        return engine_ops.query_native_seeds(query, limit=limit)

    def import_native_seeds(
        self, frame_names: Sequence[str], *, include_ancestors: bool = True
    ) -> List[str]:
        return engine_ops.materialize_native_seeds(
            self._storage, frame_names, include_ancestors=include_ancestors
        )

    def land_corpus(
        self,
        corpus_path: str,
        *,
        source_info_id: str = "",
        min_log_freq: int = 1,
        merge: bool = True,
    ) -> Dict[str, Any]:
        """清洗后语料文件或目录 ➔ 实例层草稿（阶段一）；目录逐文件展开并聚合建模清单"""
        paths = engine_ops.expand_corpus_paths(corpus_path, self._workspace_root)
        if len(paths) == 1:
            return self._storage.land_corpus(
                str(paths[0]),
                source_info_id=source_info_id,
                min_log_freq=min_log_freq,
                merge=merge,
            )
        if (source_info_id or "").strip():
            raise ValueError("目录投料不支持统一 source_info_id：每份文件以文件名作为实例主键")
        reports = [
            self._storage.land_corpus(str(path), min_log_freq=min_log_freq, merge=merge)
            for path in paths
        ]
        return engine_ops.merge_landing_reports(corpus_path, reports)

    def backfill_instances(self) -> Dict[str, Any]:
        return self._storage.backfill_instances()

    def list_instance_sources(self) -> List[str]:
        return self._storage.list_instance_sources()

    def load_instance_lines(
        self, source_info_id: str, limit: int = 0
    ) -> List[InstanceRecord]:
        return self._storage.load_instance_lines(source_info_id, limit=limit)

    def list_lex_units(self) -> List[LexUnitDefinition]:
        return self._storage.list_lex_units()

    def save_lex_units(self, units: Sequence[Dict[str, Any]]) -> List[str]:
        """AI 建模产出的链接层词元落盘（路由表 + 配价正则），实例层逐字文本零回写"""
        names: List[str] = []
        for payload in units:
            unit = LexUnitDefinition.model_validate(
                engine_ops.normalize_lex_payload(payload)
            )
            self._storage.save_lex_unit(unit)
            names.append(unit.name)
        return names

    def load_anno_index(self) -> Dict[str, Any]:
        return self._storage.load_anno_index()

    def rebuild_projections(self) -> ProjectionReport:
        return self._storage.rebuild_projections()