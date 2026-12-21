# /infra/tools/frame_knowledge_tools.py
"""知识底座运行时工具：激活 / 查询 / 建框 / 更新 / 删除 / 运维六条粗粒度通道。"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Literal, Optional

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field

from infra.observability import emit_component_status
from infra.tools.registry import ToolProviderCatalog
from protocols.knowledge import FrameKnowledgeProtocol

MAX_PREFIX_CHARS = 6000
NOT_ACTIVATED_HINT = "未命中任何框架，请按通用推理继续。"
_DISABLED = "[KNOWLEDGE_DISABLED] 知识底座未装配。"

class _ActivatePrefixInput(BaseModel):
    query: str = Field(description="用户问题、任务描述或代码上下文摘要（中英文均可）")
    include_draft: bool = Field(default=False, description="是否把草稿框架纳入激活候选")

class _ReadRefsInput(BaseModel):
    info_ids: List[str] = Field(description="要水合原文的 info_id 列表")

class _InspectInput(BaseModel):
    target: str = Field(default="", description="框架名或目录关键词（空串列出全库目录）")
    mode: Literal["frame", "catalog"] = Field(default="catalog", description="catalog=全库目录 / frame=单框架拓扑")

class _CreateInput(BaseModel):
    mode: Literal["from_prompt", "from_uri", "from_text", "split"] = Field(default="from_prompt")
    instruction: str = Field(default="", description="自然语言建框需求（from_prompt / split）")
    uri: str = Field(default="", description="本地文件或目录路径（from_uri，目录由采集层自动逐文件展开）")
    text: str = Field(default="", description="已就绪纯文本正文（from_text 直通投料，可含 <!-- page=N --> 页标或 Markdown 标题）")
    topic: str = Field(default="", description="切片主题标签（from_text 可选）")
    source: str = Field(default="", description="来源定位串（from_text 可选，默认 direct/manual_text）")
    parent_frame: str = Field(default="", description="父框架名（split）")
    child_frames_json: str = Field(default="", description="子框架 JSON（split 可选）")

class _UpdateInput(BaseModel):
    action: Literal["enrich", "add_relation", "prune_infos"] = Field(description="更新动作")
    frame_name: str = Field(default="", description="目标框架名")
    new_lex_units: List[str] = Field(default_factory=list, description="新增激活词元（enrich）")
    target_frame: str = Field(default="", description="关系目标框架名（add_relation）")
    relation_type: str = Field(default="", description="关系类型如 Uses / Inherits from")
    target_uri_prefix: str = Field(default="", description="URI 前缀（prune_infos）")

class _DeleteInput(BaseModel):
    frame_name: str = Field(description="要删除的框架名")
    policy: Literal["restrict", "reparent", "prune_edges"] = Field(default="restrict")
    force_seed: bool = Field(default=False, description="是否强制删除原生种子框架")

class _AdminInput(BaseModel):
    action: Literal["verify", "export_xml"] = Field(default="verify")
    output_dir: str = Field(default="../workspace/knowledge_vault/xml_export")

class _SeedInput(BaseModel):
    lex_units: List[str] = Field(
        description="用于检索本地 framenet_v17 的英文激活词/词元列表，如 ['create'] 或 ['translate', 'convert']",
    )
    materialize: bool = Field(
        default=True,
        description="True=自动将匹配的原生框架懒加载物化为受保护种子落盘；False=仅检索候选框架名与定义",
    )
    limit: int = Field(default=5, ge=1, le=20, description="最多匹配/物化的原生框架数量")

def _topology_payload(view: Any) -> Dict[str, Any]:
    frame = getattr(view, "frame", None)
    if frame is None:
        return {"frame_name": getattr(view, "frame_name", ""), "found": False}
    return {"frame_name": frame.frame_name, "found": True, "status": frame.status,
            "definition": frame.definition, "is_lexical": frame.is_lexical,
            "lex_units": list(frame.lex_units),
            "frame_elements": [e.model_dump() for e in frame.frame_elements],
            "relations": [r.model_dump(mode="json") for r in frame.relations],
            "source_info_ids": list(frame.source_info_ids),
            "upstream": [list(e) for e in view.upstream],
            "downstream": [list(e) for e in view.downstream], "see_also": list(view.see_also)}


@ToolProviderCatalog.register_provider(provider_id="frame_knowledge_tools", priority=14)
class FrameKnowledgeToolProvider:
    """知识底座工具提供者：仅依赖 FrameKnowledgeProtocol，零反向实现耦合"""

    def __init__(self, knowledge_engine: Optional[FrameKnowledgeProtocol] = None) -> None:
        self._engine = knowledge_engine

    async def _activate_prefix(self, query: str, include_draft: bool = False) -> str:
        if self._engine is None:
            return _DISABLED
        if not query or not query.strip():
            return "参数错误: query 不能为空"
        result = self._engine.activate_prefix(query.strip(), include_draft=include_draft)
        if not getattr(result, "is_activated", False):
            return NOT_ACTIVATED_HINT
        entry = ", ".join(item.frame_name for item in result.entry_frames)
        prefix = (result.rendered_prefix or "")[:MAX_PREFIX_CHARS]
        emit_component_status(f"📚 **[框架激活]** {entry}\n", phase="knowledge_activate")
        return f"激活框架: {entry}\n证据句柄: {list(result.source_info_ids)}\n\n{prefix}"

    async def _read_refs(self, info_ids: List[str]) -> str:
        if self._engine is None:
            return _DISABLED
        if not info_ids:
            return "参数错误: info_ids 不能为空"
        return self._engine.load_contents(info_ids)

    async def _inspect(self, target: str = "", mode: str = "catalog") -> str:
        if self._engine is None:
            return _DISABLED
        if mode == "catalog":
            entries = self._engine.search_catalog(target, top_k=10000)
            return json.dumps({"mode": "catalog", "total": len(entries), "frames": entries}, ensure_ascii=False)
        name = (target or "").strip()
        if not name:
            return "参数错误: frame 模式下 target 不能为空"
        return json.dumps(_topology_payload(self._engine.inspect_frame(name)), ensure_ascii=False)

    async def _create(self, mode: str = "from_prompt", instruction: str = "", uri: str = "",
                      text: str = "", topic: str = "", source: str = "",
                      parent_frame: str = "", child_frames_json: str = "") -> str:
        if self._engine is None:
            return _DISABLED
        if mode == "from_text":
            if not (text or "").strip():
                return "参数错误: from_text 模式下 text 不能为空"
            envelope = await self._engine.ingest_texts(
                text, source=source or "direct/manual_text",
                topic=topic or None, status="verified")
            names = [f.frame_name for f in envelope.extracted_frames]
            emit_component_status(f"🧩 **[直通投料]** {len(envelope.raw_infos)} 切片 -> {names}\n",
                                  phase="knowledge_create")
            return json.dumps({"mode": "from_text", "infos": len(envelope.raw_infos),
                               "frames": names, "trace_id": envelope.trace_id},
                              ensure_ascii=False)
        if mode == "from_uri":
            if not uri:
                return "参数错误: from_uri 模式下 uri 不能为空"
            from components.internal_knowledge.schemas.source_uri import SourceScheme, SourceURI
            envelope = await self._engine.ingest_uris(
                [SourceURI(scheme=SourceScheme.FILE, location=uri)], status="verified")
            names = [f.frame_name for f in envelope.extracted_frames]
            emit_component_status(f"🧩 **[框架摄入]** {uri} -> {names}\n", phase="knowledge_create")
            return json.dumps({"mode": "from_uri", "source": uri, "frames": names,
                               "infos": len(envelope.raw_infos)}, ensure_ascii=False)
        full = instruction.strip()
        if parent_frame and mode == "split":
            full = f"{full}\n（继承自 {parent_frame}）"
        if not full:
            return "参数错误: instruction 不能为空"
        frame = await self._engine.create_from_prompt(full, status="verified")
        emit_component_status(f"🧩 **[框架建框]** {frame.frame_name}\n", phase="knowledge_create")
        return json.dumps({"mode": mode, "frame_name": frame.frame_name, "status": frame.status,
                           "lex_units": list(frame.lex_units)}, ensure_ascii=False)

    async def _update(self, action: str = "enrich", frame_name: str = "",
                      new_lex_units: Optional[List[str]] = None, target_frame: str = "",
                      relation_type: str = "", target_uri_prefix: str = "") -> str:
        if self._engine is None:
            return _DISABLED
        if action == "enrich":
            if not frame_name:
                return "参数错误: frame_name 不能为空"
            frame = self._engine.enrich_frame(frame_name, new_lex_units=new_lex_units or [])
            return json.dumps({"action": "enrich", "frame_name": frame.frame_name,
                               "lex_units": list(frame.lex_units)}, ensure_ascii=False)
        if action == "add_relation":
            if not frame_name or not target_frame or not relation_type:
                return "参数错误: add_relation 需要 frame_name, target_frame, relation_type"
            from components.internal_knowledge.schemas.frame import FrameOutgoingRelation, FrameRelationType
            try:
                rel = FrameOutgoingRelation(
                    relation_type=FrameRelationType(relation_type), target_frame=target_frame)
                frame = self._engine.enrich_frame(frame_name, new_relations=[rel])
                return json.dumps({"action": "add_relation", "frame_name": frame.frame_name,
                                   "relations": [r.model_dump(mode="json") for r in frame.relations]},
                                  ensure_ascii=False)
            except ValueError as exc:
                return f"❌ 关系添加被拒绝: {exc}"
        if action == "prune_infos":
            if not target_uri_prefix:
                return "参数错误: prune_infos 需要 target_uri_prefix"
            info_ids = self._engine.find_infos_by_uri(target_uri_prefix)
            if not info_ids:
                return json.dumps({"action": "prune_infos", "matched": 0, "deleted": 0}, ensure_ascii=False)
            orphans = self._engine.delete_informations(info_ids)
            return json.dumps({"action": "prune_infos", "matched": len(info_ids),
                               "deleted_infos": info_ids, "orphan_frames": orphans}, ensure_ascii=False)
        return f"未知 action: {action}"

    async def _delete(self, frame_name: str, policy: str = "restrict", force_seed: bool = False) -> str:
        if self._engine is None:
            return _DISABLED
        if not frame_name:
            return "参数错误: frame_name 不能为空"
        try:
            removed = self._engine.delete_frame(frame_name, policy=policy, force_seed=force_seed)
            return json.dumps({"action": "delete", "frame_name": frame_name, "policy": policy,
                               "removed_infos": removed}, ensure_ascii=False)
        except (PermissionError, RuntimeError) as exc:
            return f"❌ 删除被拒绝: {exc}"

    async def _admin(self, action: str = "verify",
                     output_dir: str = "../workspace/knowledge_vault/xml_export") -> str:
        if self._engine is None:
            return _DISABLED
        if action == "verify":
            r = self._engine.verify_integrity()
            return json.dumps({"is_healthy": r.is_healthy, "total_frames": r.total_frames,
                               "total_informations": r.total_informations, "healed_seeds": r.healed_seeds,
                               "dangling_relations": r.dangling_relations,
                               "missing_info_refs": r.missing_info_refs}, ensure_ascii=False)
        if action == "export_xml":
            return json.dumps({"action": "export_xml", **self._engine.export_xml(output_dir)},
                              ensure_ascii=False)
        return f"未知 action: {action}"
    async def _seed(
        self,
        lex_units: List[str],
        materialize: bool = True,
        limit: int = 5,
    ) -> str:
        if self._engine is None:
            return _DISABLED
        tokens = [w.strip() for w in (lex_units or []) if w and w.strip()]
        if not tokens:
            return "参数错误: lex_units 不能为空"

        # 1. 纯通过协议接口检索候选
        candidates: Dict[str, Any] = {}
        for token in tokens:
            for item in self._engine.search_native_seeds(token, limit=limit):
                candidates.setdefault(item["frame_name"], item)
                if len(candidates) >= limit:
                    break
            if len(candidates) >= limit:
                break

        if not candidates or not materialize:
            return json.dumps(
                {"lex_units": tokens, "candidates": list(candidates.values())},
                ensure_ascii=False,
            )

        # 2. 纯通过协议接口物化落盘
        imported = self._engine.import_native_seeds(list(candidates.keys()), include_ancestors=True)
        emit_component_status(f"🌱 **[原生种子懒加载]** {tokens} -> {imported}\n", phase="knowledge_seed")
        return json.dumps(
            {"lex_units": tokens, "imported": imported, "details": list(candidates.values())},
            ensure_ascii=False,
        )

    def get_tools_for_agent(self, agent_name: str) -> List[BaseTool]:
        if self._engine is None:
            return []
        return [
            StructuredTool.from_function(coroutine=self._activate_prefix, name="knowledge__activate_prefix",
                description="【框架语义激活】按当前问题唤醒知识底座场景框架，返回框架名、证据句柄与静态认知前缀。",
                args_schema=_ActivatePrefixInput),
            StructuredTool.from_function(coroutine=self._read_refs, name="knowledge__read_refs",
                description="【原文切片水合】按 info_id 列表调取关联的原始代码/文档切片原文。",
                args_schema=_ReadRefsInput),
            StructuredTool.from_function(coroutine=self._inspect, name="knowledge__inspect",
                description="【框架勘察与目录探索】catalog=全库目录, frame=单框架完整定义与上下游关系树。",
                args_schema=_InspectInput),
            StructuredTool.from_function(coroutine=self._create, name="knowledge__create",
                description="【建框】from_prompt=自然语言建框, from_uri=源码文件摄入, from_text=已就绪纯文本直通投料(跳过采集层), split=从父框架裂变派生子框架。",
                args_schema=_CreateInput),
            StructuredTool.from_function(coroutine=self._update, name="knowledge__update",
                description="【框架更新】enrich=追加词元, add_relation=添加关系(含DAG防环), prune_infos=按URI前缀清理切片。",
                args_schema=_UpdateInput),
            StructuredTool.from_function(coroutine=self._delete, name="knowledge__delete",
                description="【框架删除】restrict=阻断, reparent=继承重挂载, prune_edges=强制剥离。种子框架默认受保护。",
                args_schema=_DeleteInput),
            StructuredTool.from_function(coroutine=self._admin, name="knowledge__admin",
                description="【知识库运维】verify=全库健康自愈检查, export_xml=导出FrameNet v17兼容XML。",
                args_schema=_AdminInput),
            StructuredTool.from_function(
                coroutine=self._seed,
                name="knowledge__seed",
                description="【按激活词懒加载原生框架】根据英文激活词检索本地framenet_v17并物化落盘为受保护种子，返回精确框架名。",
                args_schema=_SeedInput,
            ),
            
        ]