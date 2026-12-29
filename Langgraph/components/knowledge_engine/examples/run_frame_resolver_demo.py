import asyncio
import json
import shutil
import sys
from pathlib import Path
from typing import Dict, List, Optional

import spacy

# 同时兼容 from knowledge_engine... 与内部 from trigger_extractor... 导入路径
KE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KE_ROOT))
sys.path.insert(0, str(KE_ROOT.parent))

from knowledge_engine import (
    # 下游 FrameResolver 原子执行器与模型
    CandidateRouter,
    # 上游 TriggerExtractor 原子执行器
    DirectTaskDispatcher,
    FrameCreator,
    FrameDisambiguator,
    FrameElementDef,
    FrameMatchJudge,
    FrameObj,
    FrameRelation,
    FrameRelationType,
    FrameRepositoryAdapter,
    FrameSplitter,
    FrameStatus,
    FrameSynthesizer,
    HybridLUFilter,
    HybridMWEMerger,
    InstanceCommitter,
    InstanceRecord,
    InstanceRepositoryAdapter,
    # 持久化仓储
    JsonFrameRepository,
    JsonLexiconRepository,
    JsonlInstanceRepository,
    MatchDecisionType,
    MatchJudgeResult,
    RoleExtraction,
    RoleExtractor,
    TaskSkeleton,
    TextSpan,
)
from knowledge_engine.trigger_extractor.steps import SpacySyntacticParser

# =============================================================================
# 1. 本地演示推理实现（严格满足异步 SPI 契约，生产环境替换为 StructuredLLM 属性注入）
# =============================================================================
class DemoSemanticReasoner(FrameMatchJudge, FrameCreator, RoleExtractor):
    """本地规则模拟推理器：完整复现消歧匹配、结构冲突裂变、冷启动建帧与滑窗共指还原"""

    async def judge_match(
        self,
        skeleton: TaskSkeleton,
        candidate_frames: List[FrameObj],
    ) -> MatchJudgeResult:
        lu = skeleton.candidate_lu
        text = skeleton.text_raw

        # 场景 1：'确定.v' 有三个候选帧 [Certainty, Deciding, Finding_out] -> 语境消歧命中 Finding_out
        if lu == "确定.v":
            if "倾斜角度" in text or "测量" in text:
                return MatchJudgeResult(
                    decision=MatchDecisionType.MATCHED,
                    matched_frame_name="Finding_out",
                )
            return MatchJudgeResult(
                decision=MatchDecisionType.MATCHED,
                matched_frame_name="Certainty",
            )

        # 场景 2：'勾勒出.v' 候选为通用 Creating -> 触发结构焦点冲突，要求进入 FrameSplitter 裂变
        if lu == "勾勒出.v":
            return MatchJudgeResult(
                decision=MatchDecisionType.FISSION_REQUIRED,
                conflict_reason="通用 Creating 缺乏绘画工具(Instrument)与载体表面(Surface)核心焦点，需裂变子帧",
            )

        return MatchJudgeResult(
            decision=MatchDecisionType.MATCHED,
            matched_frame_name=candidate_frames[0].frame_name,
        )

    async def create_fission_frame(
        self,
        skeleton: TaskSkeleton,
        conflicted_frames: List[FrameObj],
        conflict_reason: str,
        existing_frame_names: List[str],
    ) -> Optional[FrameObj]:
        return FrameObj(
            frame_name="Creating_outline",
            definition="通过绘画工具在载体表面勾勒出物体轮廓或几何形态，使其从无到有显现的过程。",
            status=FrameStatus.AUTO_LEARNED,
            lex_units=[skeleton.candidate_lu],
            frame_elements=[
                FrameElementDef(name="Creator", definition="执行绘制动作的主体", is_core=True),
                FrameElementDef(name="Created_entity", definition="被勾勒出来的物体轮廓", is_core=True),
                FrameElementDef(name="Instrument", definition="使用的绘画工具", is_core=False),
                FrameElementDef(name="Surface", definition="承载线条的介质表面", is_core=False),
            ],
            relations=[
                FrameRelation(
                    relation_type=FrameRelationType.INHERITS_FROM,
                    target_frame="Creating",
                )
            ],
        )

    async def create_cold_start_frame(
        self,
        skeleton: TaskSkeleton,
        existing_frame_names: List[str],
    ) -> Optional[FrameObj]:
        lu = skeleton.candidate_lu
        if lu == "旋转.v":
            return FrameObj(
                frame_name="Rotating_object",
                definition="操作者使物体围绕某个轴线改变空间朝向或角度的动作。",
                status=FrameStatus.AUTO_LEARNED,
                lex_units=["旋转.v"],
                frame_elements=[
                    FrameElementDef(name="Agent", definition="执行旋转动作的主体", is_core=True),
                    FrameElementDef(name="Theme", definition="被旋转的物体", is_core=True),
                ],
                relations=[],
            )
        if lu == "观察.v":
            return FrameObj(
                frame_name="Perception_active",
                definition="感知主体有意识地通过视觉查看目标对象的形态或状态。",
                status=FrameStatus.AUTO_LEARNED,
                lex_units=["观察.v"],
                frame_elements=[
                    FrameElementDef(name="Perceiver", definition="观察主体", is_core=True),
                    FrameElementDef(name="Phenomenon", definition="被观察的对象或局部特征", is_core=True),
                ],
                relations=[],
            )
        return None

    async def extract_roles(
        self,
        skeleton: TaskSkeleton,
        locked_frame: FrameObj,
    ) -> Dict[str, RoleExtraction]:
        fname = locked_frame.frame_name
        text = skeleton.text_raw

        if fname == "Creating_outline":
            return {
                "Creator": RoleExtraction(text="画师", resolved_entity="画师"),
                "Instrument": RoleExtraction(text="炭笔", resolved_entity="炭笔"),
                "Surface": RoleExtraction(text="纸面", resolved_entity="纸面"),
                "Created_entity": RoleExtraction(text="头部的球体轮廓", resolved_entity="头部的球体轮廓"),
            }

        if fname == "Finding_out":
            return {
                "Cognizer": RoleExtraction(text=None, resolved_entity="画师"),
                "Means": RoleExtraction(text="旋转球体", resolved_entity="旋转球体"),
                "Phenomenon": RoleExtraction(text="中轴线的倾斜角度", resolved_entity="中轴线的倾斜角度"),
            }

        if fname == "Rotating_object" and "旋转它" in text:
            return {
                "Agent": RoleExtraction(text="画师", resolved_entity="画师"),
                "Theme": RoleExtraction(text="它", resolved_entity="球体"),
            }

        if fname == "Perception_active" and "观察侧面" in text:
            return {
                "Perceiver": RoleExtraction(text="画师", resolved_entity="画师"),
                "Phenomenon": RoleExtraction(text="侧面", resolved_entity="球体的侧面"),
            }

        return {
            fe.name: RoleExtraction(text=None, resolved_entity="画师")
            for fe in locked_frame.frame_elements
            if fe.is_core
        }
# =============================================================================
# 2. 初始化演示种子框架库与词表
# =============================================================================
def prepare_demo_workspace(workspace: Path) -> tuple[Path, Path, Path, Path]:
    if workspace.exists():
        shutil.rmtree(workspace)

    frames_dir = workspace / "frames"
    instances_dir = workspace / "instances"
    lexicon_dir = workspace / "lexicon"
    frames_dir.mkdir(parents=True, exist_ok=True)
    instances_dir.mkdir(parents=True, exist_ok=True)
    lexicon_dir.mkdir(parents=True, exist_ok=True)

    mwes_file = lexicon_dir / "mwes.json"
    lus_file = lexicon_dir / "lus.json"

    mwes_file.write_text(
        json.dumps(
            {
                "勾勒出": {"pos": "VERB", "is_contiguous": True, "status": "verified"},
                "进行+旋转": {"pos": "VERB", "is_contiguous": False, "status": "verified"},
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    lus_file.write_text(
        json.dumps(
            {
                "勾勒出.v": {"surface_form": "勾勒出", "pos": "VERB", "status": "verified"},
                "旋转.v": {"surface_form": "旋转", "pos": "VERB", "status": "verified"},
                "确定.v": {"surface_form": "确定", "pos": "VERB", "status": "verified"},
                "决定.v": {"surface_form": "决定", "pos": "VERB", "status": "verified"},
                "观察.v": {"surface_form": "观察", "pos": "VERB", "status": "verified"},
                "倾斜.n": {"surface_form": "倾斜", "pos": "NOUN", "status": "verified"},
                "透视.n": {"surface_form": "透视", "pos": "NOUN", "status": "verified"},
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    seeds = [
        {
            "frame_name": "Certainty",
            "definition": "认知主体内心非常肯定某件事的真实性。",
            "status": "verified",
            "hit_count": 10,
            "lex_units": ["确定.v"],
            "frame_elements": [
                {"name": "Cognizer", "definition": "持有信念的人", "is_core": True},
                {"name": "Content", "definition": "被确信的命题或事实", "is_core": True},
            ],
            "relations": [],
        },
        {
            "frame_name": "Deciding",
            "definition": "认知主体在多个候选方案中经过权衡后拍板做出选择。",
            "status": "verified",
            "hit_count": 10,
            "lex_units": ["确定.v", "决定.v"],
            "frame_elements": [
                {"name": "Cognizer", "definition": "做决定的人", "is_core": True},
                {"name": "Decision", "definition": "最终敲定的方案或人选", "is_core": True},
            ],
            "relations": [],
        },
        {
            "frame_name": "Finding_out",
            "definition": "认知主体通过观察、测量或调查，弄清楚某个客观数值、事实或状态的过程。",
            "status": "verified",
            "hit_count": 10,
            "lex_units": ["确定.v", "查明.v"],
            "frame_elements": [
                {"name": "Cognizer", "definition": "执行观察或测量动作的主体", "is_core": True},
                {"name": "Phenomenon", "definition": "被查明或测定的客观状态或数值", "is_core": True},
                {"name": "Means", "definition": "用来查明事实的具体动作手段", "is_core": False},
            ],
            "relations": [],
        },
        {
            "frame_name": "Creating",
            "definition": "创造者使原本不存在的事物产生出来的通用过程。",
            "status": "verified",
            "hit_count": 10,
            "lex_units": ["勾勒出.v", "创建.v"],
            "frame_elements": [
                {"name": "Creator", "definition": "创造者", "is_core": True},
                {"name": "Created_entity", "definition": "被创造出的事物", "is_core": True},
            ],
            "relations": [],
        },
    ]

    for seed in seeds:
        (frames_dir / f"{seed['frame_name']}.json").write_text(
            json.dumps(seed, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    return frames_dir, instances_dir, mwes_file, lus_file

# =============================================================================
# 3. 外层编排主流程（模拟 LangGraph 图节点调度全部独立原子执行器）
# =============================================================================
async def async_main() -> None:
    workspace = Path(__file__).parent / "_demo_output"
    frames_dir, instances_dir, mwes_file, lus_file = prepare_demo_workspace(workspace)

    # --- A. 实例化底层零耦合仓储与适配器 ---
    lexicon_repo = JsonLexiconRepository(mwe_file=mwes_file, lu_file=lus_file)
    raw_frame_repo = JsonFrameRepository(frames_dir=frames_dir, promotion_threshold=2)
    raw_instance_repo = JsonlInstanceRepository(instances_dir=instances_dir)

    frame_repo = FrameRepositoryAdapter(raw_frame_repo)
    instance_repo = InstanceRepositoryAdapter(raw_instance_repo)
    reasoner = DemoSemanticReasoner()

    # --- B. 实例化上游 TriggerExtractor 独立原子能力 ---
    nlp_model = spacy.load("zh_core_web_sm")
    parser = SpacySyntacticParser(nlp_model)
    mwe_merger = HybridMWEMerger(lexicon_provider=lexicon_repo)
    lu_filter = HybridLUFilter(lexicon_provider=lexicon_repo)
    dispatcher = DirectTaskDispatcher()

    # --- C. 实例化下游 FrameResolver 五大独立原子能力 ---
    router = CandidateRouter(frame_provider=frame_repo)
    disambiguator = FrameDisambiguator(frame_provider=frame_repo, match_judge=reasoner)
    splitter = FrameSplitter(frame_provider=frame_repo, frame_updater=frame_repo, frame_creator=reasoner)
    synthesizer = FrameSynthesizer(frame_provider=frame_repo, frame_updater=frame_repo, frame_creator=reasoner)
    committer = InstanceCommitter(role_extractor=reasoner, frame_updater=frame_repo, instance_writer=instance_repo)

    # --- D. 外层编排流转 ---
    sample_sentences = [
        "画师用炭笔在纸面上轻轻勾勒出头部的球体轮廓",
        "先旋转球体以确定中轴线的倾斜角度",
        "中轴线的倾斜直接决定了五官的透视方向",
        "球体是基础几何体，画师通过旋转它来观察侧面",
    ]

    window_size = 2
    print("\n" + "=" * 68)
    print("基于顶层门面与全独立原子能力执行器的端到端流水线测试")
    print("=" * 68)

    for idx, sentence in enumerate(sample_sentences):
        prev_window = sample_sentences[max(0, idx - window_size) : idx]

        # 1. 上游原子步骤编排：Parse -> MWE Merge -> LU Filter -> Dispatch
        tokens = await asyncio.to_thread(parser.parse, sentence)
        candidates = await mwe_merger.merge(sentence, tokens)
        targets = await lu_filter.filter_targets(sentence, tokens, candidates)
        targets.sort(key=lambda t: t.spans[0].start)
        upstream_tasks = [dispatcher.dispatch(sentence, t) for t in targets]

        for utask in upstream_tasks:
            spans = [
                TextSpan(span_text=sentence[s.start : s.end], start=s.start, end=s.end)
                for s in utask.target.spans
            ]

            # 2. 下游路由与半实例化
            skeleton = await router.execute(
                text_raw=utask.sentence,
                candidate_lu=utask.target.canonical_lu,
                target_spans=spans,
                prev_sentences=prev_window,
            )

            # 3. 外层条件路由（消歧 / 裂变 / 冷启动）
            locked_frame: Optional[FrameObj] = None
            is_existing_hit = False

            if skeleton.candidate_frames:
                judge_res, matched_frame = await disambiguator.execute(skeleton)
                if judge_res.decision == MatchDecisionType.MATCHED:
                    locked_frame = matched_frame
                    is_existing_hit = True
                elif judge_res.decision == MatchDecisionType.FISSION_REQUIRED:
                    locked_frame = await splitter.execute(skeleton, judge_res.conflict_reason)
            else:
                locked_frame = await synthesizer.execute(skeleton)

            if locked_frame is None:
                print(f"\n[噪音过滤] 句子: '{sentence}' 中的词元 '{utask.target.canonical_lu}' 未通过冷启动筛选")
                continue

            # 4. 二阶段水合抽取与原子提交
            record: InstanceRecord = await committer.execute(
                skeleton=skeleton,
                locked_frame=locked_frame,
                is_existing_frame_hit=is_existing_hit,
            )

            print(f"\n[提交成功] 句子: {record.text_raw}")
            print(f"  ├─ 激活词元: {record.lu}  --->  锁定语义帧: 【{record.frame_name}】 (既有命中={is_existing_hit})")
            for role_name, role_val in record.roles.items():
                raw_txt = f"'{role_val.text}'" if role_val.text else "None(表层省略)"
                print(f"  ├─ 槽位 [{role_name}]: 原文={raw_txt}  =>  标准实体='{role_val.resolved_entity}'")

    raw_frame_repo.flush()
    lexicon_repo.flush()
    print("\n" + "=" * 68)
    print(f"测试完成！产物已落盘至: {workspace.resolve()}")

if __name__ == "__main__":
    asyncio.run(async_main())
