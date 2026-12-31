from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import sys
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

# 强制日志输出到 stderr，严禁污染 MCP stdout 通信通道
logging.basicConfig(level=logging.ERROR, stream=sys.stderr)

KE_ROOT = Path(__file__).resolve().parent
os.chdir(KE_ROOT)
sys.path.insert(0, str(KE_ROOT))
sys.path.insert(0, str(KE_ROOT.parent))

from mcp.server.fastmcp import FastMCP

from knowledge_engine import (
    CandidateRouter,
    DirectTaskDispatcher,
    EngineConfig,
    FrameElementDef,
    FrameObj,
    FrameRelation,
    FrameRelationType,
    FrameRepositoryAdapter,
    FrameStatus,
    FrameTopologyExplorer,
    HybridLUFilter,
    HybridMWEMerger,
    InstanceRecord,
    InstanceRepositoryAdapter,
    InstanceRetriever,
    JsonFrameRepository,
    JsonLexiconRepository,
    JsonlInstanceRepository,
    RoleExtraction,
    TextSpan,
)

mcp = FastMCP("knowledge_engine")
cfg = EngineConfig.load()

lexicon_repo = JsonLexiconRepository(
    mwe_file=cfg.storage.mwes_path,
    lu_file=cfg.storage.lus_path,
)
raw_frame_repo = JsonFrameRepository(
    frames_dir=cfg.storage.frames_path,
    promotion_threshold=cfg.lifecycle.promotion_threshold,
    zombie_ttl_days=cfg.lifecycle.zombie_ttl_days,
)
raw_instance_repo = JsonlInstanceRepository(
    instances_dir=cfg.storage.instances_path,
)

frame_adapter = FrameRepositoryAdapter(raw_frame_repo)
instance_adapter = InstanceRepositoryAdapter(raw_instance_repo)

# 懒加载本地 NLP 解析器（防启动握手超时）
_parser_instance: Any = None
_parser_lock = threading.Lock()

def _get_parser() -> Any:
    global _parser_instance
    if _parser_instance is None:
        with _parser_lock:
            if _parser_instance is None:
                import spacy
                from knowledge_engine.trigger_extractor.steps import SpacySyntacticParser
                _parser_instance = SpacySyntacticParser(spacy.load(cfg.nlp.spacy_model))
    return _parser_instance

# 增加后台预热线程（不阻塞 MCP 启动握手，2秒后静默就绪）
threading.Thread(target=_get_parser, name="SpacyWarmup", daemon=True).start()

# 纯本地规则模式（ai_judge=None，零外部 API 依赖）
mwe_merger = HybridMWEMerger(lexicon_provider=lexicon_repo, ai_judge=None)
lu_filter = HybridLUFilter(lexicon_provider=lexicon_repo, ai_judge=None)
dispatcher = DirectTaskDispatcher()
router = CandidateRouter(frame_provider=frame_adapter)
explorer = FrameTopologyExplorer(frame_provider=frame_adapter)
retriever = InstanceRetriever(instance_reader=instance_adapter)

# 在 mcp_server.py 中新增辅助工具，专门让 OpenCode 扮演 MWEJudge 与 LUJudge
@mcp.tool()
def save_lexicon_judgments(
    verified_mwes: List[Dict[str, Any]],
    verified_lus: List[Dict[str, Any]],
    ignored_words: List[str],
) -> str:
    """
    接收 Agent 对模糊搭配(MWE)和未知词(LU)的判别结果，直接沉淀到本地词表（下次查询 0 Token 直推）：
    - verified_mwes: 连续词不带加号如 [{"pattern_key": "勾勒出", "pos": "VERB", "is_contiguous": true, "sentence": "..."}]；非连续词带加号如 {"pattern_key": "进行+旋转", "is_contiguous": false}
    - verified_lus: [{"canonical_lu": "倾斜.n", "surface_form": "倾斜", "pos": "NOUN", "sentence": "..."}]
    - ignored_words: ["画师", "炭笔"] (纯物理实体或噪音，忽略不入库)
    """
    for m in verified_mwes:
        lexicon_repo.enqueue_update(
            "MWE", m["pattern_key"],
            {"pos": m.get("pos", "VERB"), "is_contiguous": m.get("is_contiguous", True)},
            m.get("sentence", ""),
        )
    for l in verified_lus:
        lexicon_repo.enqueue_update(
            "LU", l["canonical_lu"],
            {"surface_form": l["surface_form"], "pos": l.get("pos", "VERB")},
            l.get("sentence", ""),
        )
    lexicon_repo.flush()
    return json.dumps({"status": "lexicon_updated", "mwe_count": len(verified_mwes), "lu_count": len(verified_lus)}, ensure_ascii=False)

# 新增读侧跨帧实体/关键词反查工具（让线上排障一步直达相关帧，绝不误调写侧工具）
@mcp.tool()
def search_instances_by_entity(keyword: str, limit: int = 5) -> str:
    """
    【读侧快捷反查】直接按文件名、脚本名、报错关键字或标准实体名跨所有语义帧检索历史案例（无需预先知道 frame_name）。
    线上报错排查时优先调用此工具，可瞬间定位命中的 frame_name 与历史根因实体。
    """
    matched_records: List[dict] = []
    for fname in frame_adapter.list_all_frame_names():
        records = retriever.retrieve_by_frame(frame_name=fname, limit=20)
        for r in records:
            if keyword in r.text_raw or any(keyword in rv.resolved_entity for rv in r.roles.values()):
                matched_records.append(r.model_dump(mode="json"))
                if len(matched_records) >= limit:
                    return json.dumps(matched_records, ensure_ascii=False, indent=2)
    return json.dumps(matched_records, ensure_ascii=False, indent=2)

@mcp.tool()
def list_available_frames() -> str:
    """获取当前知识底座中所有已沉淀的语义帧名称列表（执行任务或写入前先检索）"""
    names = frame_adapter.list_all_frame_names()
    return json.dumps({"frames": names, "total": len(names)}, ensure_ascii=False, indent=2)

@mcp.tool()
def explore_frame_context(frame_name: str) -> str:
    """
    查询指定语义帧的认知前缀（自动按规则向上扩散继承的 Core FEs 必填参数、前置步骤与后置因果，隔离 See also 干扰）。
    """
    diffused = explorer.diffuse_prefix(frame_name)
    if diffused is None:
        return json.dumps({"error": f"未找到语义帧 '{frame_name}'"}, ensure_ascii=False)
    return json.dumps(diffused.model_dump(mode="json"), ensure_ascii=False, indent=2)

@mcp.tool()
def query_event_instances(
    frame_name: str,
    entity_filter: Optional[str] = None,
    limit: int = 5,
) -> str:
    """按语义帧名称和可选标准实体名检索历史高密度结构化实例"""
    records = retriever.retrieve_by_frame(
        frame_name=frame_name,
        entity_filter=entity_filter,
        limit=limit,
    )
    return json.dumps([r.model_dump(mode="json") for r in records], ensure_ascii=False, indent=2)

@mcp.tool()
async def prepare_extraction_candidates(raw_text: str) -> str:
    """
    【写侧第 1 步】对自然语言段落执行本地词法切分、MWE合并与词表路由（0 Token 消耗）：
    - 返回每句话的粗候选词列表、已匹配词表直推的候选框架完整定义（含 Core FEs 槽位约束）以及前文滑窗。
    - OpenCode 拿到结果后，由自身直接完成语义消歧/新帧归纳与角色槽位共指还原，再调用 commit_structured_knowledge 落盘。
    """
    sentences = [p.strip() for p in re.split(r"[。！？\n]+", raw_text.strip()) if p.strip()]
    if not sentences:
        return json.dumps({"status": "empty", "sentences": []}, ensure_ascii=False)

    parser = await asyncio.to_thread(_get_parser)
    batch_tokens = await asyncio.to_thread(parser.parse_batch, sentences)
    window_size = cfg.lifecycle.context_window_size
    prepared_items = []

    for idx, (sent, tokens) in enumerate(zip(sentences, batch_tokens)):
        prev_window = sentences[max(0, idx - window_size) : idx]
        cands = await mwe_merger.merge(sent, tokens)
        verified_targets = await lu_filter.filter_targets(sent, tokens, cands)

        # 汇总已验证词元匹配的候选帧定义（供 OpenCode 直接对照填槽）
        matched_candidates = []
        for target in verified_targets:
            skeleton = await router.execute(sent, target.canonical_lu, [], prev_window)
            frame_defs = []
            for fname in skeleton.candidate_frames:
                fobj = frame_adapter.get_frame(fname)
                if fobj:
                    frame_defs.append({
                        "frame_name": fobj.frame_name,
                        "definition": fobj.definition,
                        "frame_elements": [fe.model_dump(mode="json") for fe in fobj.frame_elements],
                    })
            matched_candidates.append({
                "canonical_lu": target.canonical_lu,
                "candidate_frames": frame_defs,
            })

        # 同时提供未命中词典的实词候选（供 OpenCode 发现冷启动新事件词）
        unregistered_words = [
            {"word": c.surface_form, "pos": c.pos}
            for c in cands
            if c.pos in {"VERB", "NOUN", "ADJ"}
        ]

        prepared_items.append({
            "sentence": sent,
            "prev_sentences": prev_window,
            "verified_triggers": matched_candidates,
            "raw_content_words": unregistered_words,
        })

    return json.dumps(
        {
            "existing_frame_names": frame_adapter.list_all_frame_names(),
            "items": prepared_items,
        },
        ensure_ascii=False,
        indent=2,
    )

@mcp.tool()
async def commit_structured_knowledge_batch(
    items: List[Dict[str, Any]],
) -> str:
    """
    【写侧第 2 步：批量原子提交】一次性接收 OpenCode 推理完成的整段话语义帧归属、词表与角色槽位，执行原子落盘并刷新内存三索引。
    items 列表中每个元素（dict）的必填与可选字段如下：
    - frame_name (str, 必填): FrameNet 风格首字母大写下划线分词（如 Creating_outline）
    - definition (str, 必填): 1~2 句话场景定义（命中已有帧时可简述或复用原定义）
    - lu (str, 必填): 标准化激活词（格式 <词形>.<v|n|a|adv>，如 勾勒出.v）
    - sentence (str, 必填): 原始完整单句
    - core_elements (list[dict], 必填): [{"name": "Agent", "definition": "...", "is_core": true}]
    - roles (dict, 必填): {"Agent": {"text": "原文片段或null", "resolved_entity": "共指还原后的标准实体名"}}
    - relations (list[dict], 可选): [{"relation_type": "Inherits from|Precedes|Is Causative of|Subframe of|Uses|Perspective on|Is Inchoative of|See also", "target_frame": "目标帧"}]
    - is_mwe (bool, 可选): 若 lu 属于多词表达设为 true（连续词存如 "勾勒出"，非连续词存如 "进行+旋转"）
    - mwe_pattern_key (str, 可选): 仅当非连续 MWE 时填写（如 "进行+旋转"），连续 MWE 留空自动取词形
    """
    if not items:
        return json.dumps({"status": "empty", "committed_count": 0}, ensure_ascii=False)

    pos_map = {"v": "VERB", "n": "NOUN", "a": "ADJ", "adv": "ADV"}
    committed_results: List[Dict[str, Any]] = []

    for item in items:
        frame_name: str = item["frame_name"]
        definition: str = item.get("definition", "")
        lu: str = item["lu"]
        sentence: str = item["sentence"]
        core_elements: List[Dict[str, Any]] = item.get("core_elements", [])
        roles: Dict[str, Dict[str, Optional[str]]] = item.get("roles", {})
        relations: List[Dict[str, str]] = item.get("relations") or []
        is_mwe: bool = bool(item.get("is_mwe", False))
        mwe_pattern_key: Optional[str] = item.get("mwe_pattern_key")

        # 1. 同步沉淀词表（连续 MWE 不带 '+'，非连续 MWE 带 '+'）
        surface = lu.split(".")[0]
        pos_tag = pos_map.get(lu.split(".")[-1], "VERB") if "." in lu else "VERB"
        lexicon_repo.enqueue_update("LU", lu, {"surface_form": surface, "pos": pos_tag}, sentence)
        if is_mwe:
            if mwe_pattern_key and "+" in mwe_pattern_key:
                lexicon_repo.enqueue_update("MWE", mwe_pattern_key, {"pos": pos_tag, "is_contiguous": False}, sentence)
            else:
                lexicon_repo.enqueue_update("MWE", surface, {"pos": pos_tag, "is_contiguous": True}, sentence)

        # 2. 检查或新建/更新本体框架（同批次内后续句子可直接命中前面刚建好的新帧）
        existing = frame_adapter.get_frame(frame_name)
        is_new = existing is None
        if existing is None:
            rels: List[FrameRelation] = []
            for r in relations:
                try:
                    rels.append(FrameRelation(relation_type=FrameRelationType(r["relation_type"]), target_frame=r["target_frame"]))
                except (KeyError, ValueError):
                    continue

            new_frame = FrameObj(
                frame_name=frame_name,
                definition=definition,
                status=FrameStatus.AUTO_LEARNED,
                lex_units=[lu],
                frame_elements=[
                    FrameElementDef(
                        name=fe["name"],
                        definition=fe.get("definition", ""),
                        is_core=bool(fe.get("is_core", True)),
                    )
                    for fe in core_elements
                ],
                relations=rels,
            )
            frame_adapter.save_new_frame(new_frame)
        else:
            if lu not in existing.lex_units:
                frame_adapter.bind_lu_to_frame(frame_name, lu)
            frame_adapter.enqueue_hit(frame_name)

        # 3. 写入高密度实例图谱
        start_idx = sentence.find(surface)
        spans = (
            [TextSpan(span_text=surface, start=start_idx, end=start_idx + len(surface))]
            if start_idx != -1
            else []
        )
        parsed_roles = {
            k: RoleExtraction(text=v.get("text"), resolved_entity=v.get("resolved_entity") or "")
            for k, v in roles.items()
            if v.get("resolved_entity")
        }

        record = InstanceRecord(
            frame_name=frame_name,
            lu=lu,
            text_raw=sentence,
            target_spans=spans,
            roles=parsed_roles,
        )
        instance_adapter.append(record)
        committed_results.append({
            "frame_name": frame_name,
            "lu": lu,
            "anno_id": record.anno_id,
            "is_new_frame": is_new,
        })

    # 整批处理完后统一刷盘一次，极大降低磁盘 I/O
    await asyncio.to_thread(raw_frame_repo.flush)
    await asyncio.to_thread(lexicon_repo.flush)

    return json.dumps(
        {
            "status": "committed",
            "committed_count": len(committed_results),
            "results": committed_results,
        },
        ensure_ascii=False,
        indent=2,
    )

@mcp.tool()
def link_frame_relations(
    source_frame: str,
    relations: List[Dict[str, str]],
) -> str:
    """
    【写侧图谱治理】为已存在的 source_frame 补充单向主动正向关系边（自动去重、校验目标帧存在性并热更新内存反向索引）。
    - source_frame: 起点框架名称（如 "Artifact_production"）
    - relations: [{"relation_type": "Inherits from|Uses|Subframe of|Precedes|Perspective on|Is Causative of|Is Inchoative of|See also", "target_frame": "目标帧名称"}]
    """
    existing = frame_adapter.get_frame(source_frame)
    if existing is None:
        return json.dumps({"error": f"起点框架 '{source_frame}' 不存在"}, ensure_ascii=False)

    all_names = set(frame_adapter.list_all_frame_names())
    current_pairs = {(r.relation_type, r.target_frame) for r in existing.relations}
    added: List[Dict[str, str]] = []
    skipped: List[str] = []

    updated_relations = list(existing.relations)
    for r in relations:
        rel_type_str = r.get("relation_type", "")
        target = r.get("target_frame", "")
        if target not in all_names:
            skipped.append(f"目标框架不存在: {target}")
            continue
        if target == source_frame:
            skipped.append(f"禁止自环: {target}")
            continue
        try:
            rel_enum = FrameRelationType(rel_type_str)
        except ValueError:
            skipped.append(f"非法关系类型(严禁传反向标签): {rel_type_str}")
            continue

        if (rel_enum, target) not in current_pairs:
            updated_relations.append(FrameRelation(relation_type=rel_enum, target_frame=target))
            current_pairs.add((rel_enum, target))
            added.append({"relation_type": rel_enum.value, "target_frame": target})

    if added:
        # 构造更新后的 FrameObj 并复用 save_new_frame 原子覆写磁盘 + 刷新内存双索引
        updated_frame = existing.model_copy(update={"relations": updated_relations})
        frame_adapter.save_new_frame(updated_frame)
        raw_frame_repo.flush()

    return json.dumps(
        {
            "status": "linked" if added else "no_changes",
            "source_frame": source_frame,
            "added_relations": added,
            "skipped_reasons": skipped,
        },
        ensure_ascii=False,
        indent=2,
    )
    
@mcp.tool()
def update_frame_definition(
    frame_name: str,
    new_definition: str,
) -> str:
    """
    【写侧图谱治理】覆写已存在框架的 definition 描述（用于消除单次表层动作过拟合，提纯为客观契约/状态定义）。
    """
    existing = frame_adapter.get_frame(frame_name)
    if existing is None:
        return json.dumps({"error": f"语义帧 '{frame_name}' 不存在"}, ensure_ascii=False)
    if not new_definition.strip():
        return json.dumps({"error": "new_definition 不能为空"}, ensure_ascii=False)

    updated_frame = existing.model_copy(update={"definition": new_definition.strip()})
    frame_adapter.save_new_frame(updated_frame)
    raw_frame_repo.flush()
    return json.dumps({"status": "definition_updated", "frame_name": frame_name, "definition": updated_frame.definition}, ensure_ascii=False)
    
if __name__ == "__main__":
    mcp.run(transport="stdio")
