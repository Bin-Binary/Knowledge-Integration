"""问题定位场景端到端验收：意图识别 -> 路由调度 -> 根因定位代理 全链路打通。"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from components.agents.registry import AgentPluginCatalog  # noqa: E402
from components.agents.root_cause_diagnosis_agent import RootCauseDiagnosisAgent  # noqa: E402
from components.agents.root_cause_source import (  # noqa: E402
    looks_like_log as _looks_like_log,
    read_workspace_log as _read_workspace_log,
)
from components.intent.hybrid_recognizer import HybridIntentRecognizer  # noqa: E402
from components.routing.router import CatalogRouter  # noqa: E402
from config.business_config import load_business_config  # noqa: E402
from schemas import AgentStatus, RouteContext, RouteDecision  # noqa: E402

_AGENT_ID = "root_cause_diagnosis_agent"
_LOG = "\n".join(
    [
        "[INFO] Start to download glog-0.6.0",
        "decompress glog package failed",
        "fatal error: glog/logging.h: No such file or directory",
        "FAILED tests/test_api.py::test_health - AssertionError: 500",
    ]
)
_UNKNOWN_LOG = "\n".join(
    [
        "CMake Error at CMakeLists.txt:12 (find_package):",
        '  Could not find a package configuration file provided by "gRPC" with',
        "  any of the following names:",
        "    gRPCConfig.cmake",
    ]
)


class _AsyncFakeLLM:
    """异步结构化 LLM 桩：记录协程实际运行的循环，用于校验跨线程调度是否回到主循环"""

    def __init__(self) -> None:
        self.loops: list = []

    async def generate_structured(self, messages, response_schema, **kwargs):
        self.loops.append(asyncio.get_running_loop())
        self.user_content = messages[-1]["content"]
        return {
            "root_cause": "CMake find_package 未找到 gRPC 配置，构建在依赖解析阶段直接中止",
            "evidence_slices": ["L1-L4(x1) CMake Error at CMakeLists.txt:12 (find_package)"],
            "notes": "缺少 gRPCConfig.cmake，需先安装 gRPC 或设置 gRPC_DIR",
            "proposal_type": "new_problem_type",
            "problem_type": "cmake_dependency_missing",
            "category": "build",
            "patterns": ['Could not find a package configuration file provided by "'],
            "core_fields": {
                "conflict_type": "dependency_missing",
                "target_component": "cmake",
            },
            "summary": "CMake find_package 未找到依赖配置",
        }


def _business_cfg():
    return load_business_config(
        _ROOT / "config" / "intent_catalog.json",
        _ROOT / "config" / "route_catalog.json",
    )


def test_intent_route_and_plugin_are_wired() -> None:
    """目录三件套一致：意图已定义、路由已映射、目标节点已注册"""
    biz = _business_cfg()
    intents = {item.intent for item in biz.intent_catalog.intents}
    assert "root_cause_diagnosis" in intents
    assert biz.route_catalog.routes["root_cause_diagnosis"].target_node == _AGENT_ID
    AgentPluginCatalog.discover("components.agents")
    assert _AGENT_ID in AgentPluginCatalog.all_specs()
    assert AgentPluginCatalog.all_specs()[_AGENT_ID].agent_cls is RootCauseDiagnosisAgent


@pytest.mark.asyncio
async def test_command_trigger_runs_full_diagnosis_chain() -> None:
    """/diagnose 指令：快路径意图命中 -> 路由到本代理 -> 产出确定性定界结论"""
    biz = _business_cfg()
    ctx = RouteContext(session_id="s1", current_input=f"/diagnose {_LOG}")
    intent = await HybridIntentRecognizer(biz.intent_catalog).recognize(ctx)
    assert intent is not None and intent.intent == "root_cause_diagnosis"
    decision = await CatalogRouter(biz.route_catalog).dispatch(ctx, intent)
    assert decision.target_node == _AGENT_ID

    agent = RootCauseDiagnosisAgent(llm_client=None, knowledge_engine=None, workspace_root=".")
    response = await agent.run(ctx, decision)
    assert response.status is AgentStatus.COMPLETED
    assert response.metadata["problem_type"] == "artifact_missing"
    assert response.metadata["route_path"] == "CASCADE_CANDIDATES"
    assert response.metadata["slice_anchors"]
    assert response.steps and response.steps[-1].action == "direct"
    assert "根因定位结论" in response.final_answer
    assert "emit_human_review_card" in response.final_answer


@pytest.mark.asyncio
async def test_natural_language_trigger_requires_log_body() -> None:
    """纯指令句命中意图但无日志正文：返回 NEEDS_INPUT 澄清话术，不把指令当日志"""
    biz = _business_cfg()
    ctx = RouteContext(session_id="s2", current_input="帮我定位这段构建日志的根因")
    intent = await HybridIntentRecognizer(biz.intent_catalog).recognize(ctx)
    assert intent is not None and intent.intent == "root_cause_diagnosis"
    decision = await CatalogRouter(biz.route_catalog).dispatch(ctx, intent)

    agent = RootCauseDiagnosisAgent(llm_client=None, knowledge_engine=None, workspace_root=".")
    response = await agent.run(ctx, decision)
    assert response.status is AgentStatus.NEEDS_INPUT
    assert "日志" in response.final_answer


def test_log_shape_guard_and_workspace_path_boundary(tmp_path: Path) -> None:
    """日志形态守卫 + 工作区越界路径拒绝（越界读取一律降级为 None）"""
    assert _looks_like_log(_LOG) is True
    assert _looks_like_log("undefined reference to foo") is True
    assert _looks_like_log("帮我定位根因") is False

    inside = tmp_path / "build.log"
    inside.write_text(_LOG, encoding="utf-8")
    loaded = _read_workspace_log("build.log", tmp_path)
    assert loaded is not None and loaded[1] == "build.log"

    outside = _ROOT / "config" / "intent_catalog.json"
    assert _read_workspace_log(str(outside), tmp_path) is None
    assert _read_workspace_log("../outside.log", tmp_path) is None


@pytest.mark.asyncio
async def test_command_with_path_arg_resolves_workspace_file(tmp_path: Path) -> None:
    """`/diagnose <路径>` 场景：命令槽位 raw_arg 是路径令牌时自动转读盘，不再当作正文"""
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    (log_dir / "build.log").write_text(_LOG, encoding="utf-8")
    ctx = RouteContext(session_id="s4", current_input="/diagnose logs/build.log")
    decision = RouteDecision(
        target_node=_AGENT_ID,
        params={"raw_arg": "logs/build.log", "intent": "root_cause_diagnosis"},
    )
    agent = RootCauseDiagnosisAgent(llm_client=None, knowledge_engine=None, workspace_root=str(tmp_path))
    response = await agent.run(ctx, decision)
    assert response.status is AgentStatus.COMPLETED
    assert response.metadata["log_name"] == "build.log"
    assert response.metadata["problem_type"] == "artifact_missing"


@pytest.mark.asyncio
async def test_workspace_log_path_is_used_when_no_inline_body(tmp_path: Path) -> None:
    """路由槽位给出工作区内日志路径时，代理直接读取文件并完成诊断"""
    (tmp_path / "build.log").write_text(_LOG, encoding="utf-8")
    ctx = RouteContext(session_id="s3", current_input="根因定位")
    decision = RouteDecision(
        target_node=_AGENT_ID,
        params={"log_path": "build.log", "intent": "root_cause_diagnosis"},
    )
    agent = RootCauseDiagnosisAgent(llm_client=None, knowledge_engine=None, workspace_root=str(tmp_path))
    response = await agent.run(ctx, decision)
    assert response.status is AgentStatus.COMPLETED
    assert response.metadata["log_name"] == "build.log"
    assert response.metadata["problem_type"] == "artifact_missing"


@pytest.mark.asyncio
async def test_missing_workspace_path_is_reported_not_swallowed(tmp_path: Path) -> None:
    """`/diagnose <工作区内不存在的相对路径>`：必须明确回报告路径未找到，不能静默吞掉"""
    ctx = RouteContext(session_id="s7", current_input="/diagnose string.log")
    decision = RouteDecision(
        target_node=_AGENT_ID,
        params={"raw_arg": "string.log", "intent": "root_cause_diagnosis"},
    )
    agent = RootCauseDiagnosisAgent(llm_client=None, knowledge_engine=None, workspace_root=str(tmp_path))
    response = await agent.run(ctx, decision)
    assert response.status is AgentStatus.NEEDS_INPUT
    assert "string.log" in response.final_answer
    assert "不存在" in response.final_answer
    assert str(tmp_path) in response.final_answer


@pytest.mark.asyncio
async def test_unknown_fragment_llm_clustering_returns_to_main_loop() -> None:
    """未命中指纹触发 LLM 聚类时，协程必须回到主事件循环执行并真实产出提案。

    回归点：TriageEngine 在工作线程内 asyncio.run 会新建并关闭循环，共享异步客户端
    连接池跨循环复用将抛 Event loop is closed，演进拟议被静默丢弃（诊断里只剩
    llm_clustering 错误），知识库不会落盘草稿。
    """
    fake = _AsyncFakeLLM()
    agent = RootCauseDiagnosisAgent(llm_client=fake, knowledge_engine=None, workspace_root=".")
    ctx = RouteContext(session_id="s6", current_input=f"/diagnose {_UNKNOWN_LOG}")
    decision = RouteDecision(
        target_node=_AGENT_ID,
        params={"raw_log": _UNKNOWN_LOG, "intent": "root_cause_diagnosis"},
    )
    main_loop = asyncio.get_running_loop()
    response = await agent.run(ctx, decision)
    assert response.status is AgentStatus.COMPLETED
    assert fake.loops == [main_loop]
    diagnostics = response.metadata["diagnostics"]
    assert "llm_clustering" not in diagnostics
    assert diagnostics["llm_proposal"]["problem_type"] == "cmake_dependency_missing"
    assert "【根因】" in response.final_answer
    assert "【日志切片】" in response.final_answer
    assert "【备注】" in response.final_answer
    for noise in ("根因定位结论", "处置指令", "演进拟议", "日志切片锚点", "诊断轨迹", "核心槽位", "归入大类"):
        assert noise not in response.final_answer


@pytest.mark.asyncio
async def test_hit_path_also_uses_ai_narrative() -> None:
    """命中大类时同样由 AI 组织话术：同一大类下日志内容各不相同，程序模板覆盖不了差异"""
    fake = _AsyncFakeLLM()
    agent = RootCauseDiagnosisAgent(llm_client=fake, knowledge_engine=None, workspace_root=".")
    ctx = RouteContext(session_id="s9", current_input=f"/diagnose {_LOG}")
    decision = RouteDecision(
        target_node=_AGENT_ID,
        params={"raw_log": _LOG, "intent": "root_cause_diagnosis"},
    )
    response = await agent.run(ctx, decision)
    assert response.status is AgentStatus.COMPLETED
    assert response.metadata["route_path"] == "CASCADE_CANDIDATES"
    assert "【根因】" in response.final_answer
    assert "命中大类" in fake.user_content
    assert "日志切片台账" in fake.user_content
    assert "artifact_missing" not in fake.user_content
    assert "## AI 兜底结论" not in response.final_answer
    assert "artifact_missing" not in response.final_answer
    for noise in ("根因定位结论", "处置指令", "演进拟议", "日志切片锚点", "诊断轨迹"):
        assert noise not in response.final_answer
    assert "llm_proposal" in response.metadata["diagnostics"]
    assert "inbox_proposal_id" not in response.metadata["diagnostics"]


@pytest.mark.asyncio
async def test_ai_fallback_receives_structured_ledger_not_bare_lines() -> None:
    """AI 兜底输入必须是切片台账（含 L4 签名时间线），而非仅 10 条裸错误行"""
    log = "\n".join(
        [
            f"2026-12-21 10:00:{idx:02d} | INFO | [tr_x] | [r3_c1] | svc | normal step {idx}"
            for idx in range(20)
        ]
        + [
            "2026-12-21 10:01:00 | WARNING | [tr_x] | [r3_c1] | telemetry | ❌ Tool FAILED: create_frame | FileExistsError: 框架 'Code_Refactoring' 已存在",
            "2026-12-21 10:01:01 | ERROR   | [tr_x] | [r3_c1] | runner | FileExistsError: 框架 'Code_Refactoring' 已存在，更新阶段走 enrich_frame 路径",
        ]
    )
    fake = _AsyncFakeLLM()
    agent = RootCauseDiagnosisAgent(llm_client=fake, knowledge_engine=None, workspace_root=".")
    ctx = RouteContext(session_id="s8", current_input=f"/diagnose {log}")
    decision = RouteDecision(
        target_node=_AGENT_ID,
        params={"raw_log": log, "intent": "root_cause_diagnosis"},
    )
    response = await agent.run(ctx, decision)
    assert response.status is AgentStatus.COMPLETED
    assert "L4 错误签名时间线台账" in fake.user_content
    assert "L0/L3 量化画像" in fake.user_content


def test_localize_problem_type_to_chinese() -> None:
    """正文里的英文大类标识必须统一转中文，用户侧不出现 artifact_missing 这类内部枚举"""
    from components.agents.root_cause_diagnosis_agent import _localize
    from components.incident_triage import default_config_dir, load_taxonomy

    taxonomy = load_taxonomy(default_config_dir() / "taxonomy.json")
    text = "命中 artifact_missing，置信度 0.60；未命中 compile_error"
    localized = _localize(text, taxonomy)
    assert "artifact_missing" not in localized
    assert "compile_error" not in localized
    assert "制品/依赖包缺失" in localized
    assert "编译期头文件缺失或符号未声明" in localized


def test_ledger_signature_ignores_trace_id_and_duration() -> None:
    """同一缺陷不同 trace_id / 不同耗时必须收敛为同一条台账签名。

    回归点：trace_id 与耗时曾未被归一化，导致同一 FileExistsError 按运行批次与
    耗时被切成多条签名，异常收敛失效，台账首条不再是真正的首要嫌疑根因。
    """
    from components.log_slicing import slice_log_text

    lines = [
        f"2026-12-21 10:00:0{i} | WARNING | [tr_abcdef12345{i}] | [r3_c1] | telemetry | "
        f"[DeepAgent:workspace_builder] ❌ Tool FAILED: knowledge__create_frame ({1000 + i}ms) | "
        "FileExistsError: 框架 'Code_Refactoring' 已存在，更新阶段走 enrich_frame 路径"
        for i in range(3)
    ]
    slices = slice_log_text("\n".join(lines), log_name="sig.log")
    summary = next(item for item in slices if item.anchor.startswith("spec_summary"))
    entries = [ln for ln in summary.text.splitlines() if ln.strip().startswith("1. [首现")]
    assert len(entries) == 1
    assert "(x3)" in entries[0]
    assert "FileExistsError" in entries[0]
    assert "knowledge__create_frame" in entries[0]