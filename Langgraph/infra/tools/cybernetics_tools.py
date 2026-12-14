# infra/tools/cybernetics_tools.py
"""
====================================================================================================
[控制论认知原语工具集 — 活动(Activity) ➔ 过程(Process) ➔ 事件(Event) 并发因果拓扑]
====================================================================================================

整体本体论闭环与并行分叉/汇聚（Fork-Join DAG）示意图：

                        [ GovernorActivity (唯一控制中枢 / 编排施动者) ]
                                        │
                       ┌────────────────┼────────────────┐  <-- 1. 并发分叉 (Fork):
                       ▼                ▼                ▼      并行派生 N 个独立演化过程，互不阻塞
                  [Process 1]      [Process 2]      [Process 3]
                 (risk: HIGH)     (risk: MED)      (risk: STATIC)
                  t_end = 10s      t_end = 45s      t_end = 300s
                       │                │                │
                       ▼                ▼                ▼  <-- 2. 物理实证 & 独立坍缩 (Verify & Strip):
                   [Event 1]        [Event 2]        [Event 3]      • cybernetics__verify_artifacts() 验真物理落盘防撒谎
                 (保质期: 60s)    (保质期: 1800s)  (保质期: 86400s) • cybernetics__culminate_process() 凝固为有界印记
                       │                │                │            (若为超时/过载止损则抛出 ProcessCulminationRelaySignal 接力)
                       └────────────────┼────────────────┘  <-- 3. 汇聚重注入 (Join & Counter-Bite):
                                        ▼                       cybernetics__reinject_baseline([E1, E2, E3])
                             ┌─────────────────────┐
                             │ 汇聚相位滞后校验:    │
                             │ • E1: lag=290s > 60s│──> 🚨 触发 [印记反噬]：精准剔除 E1，提示局部重刷
                             │ • E2: lag=255s OK   │──> ✅ 保留 E2 静态印记
                             │ • E3: lag=0s   OK   │──> ✅ 保留 E3 静态印记
                             └─────────────────────┘
                                        │
                                        ▼
                                  [Process 4]               <-- 携带鲜活基线上下文开启下一阶段演化
====================================================================================================
"""

from __future__ import annotations

import logging
import os
import time
from typing import Any, Dict, List, Literal, Optional, Sequence

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field

from infra.cybernetics.activity import BaseGovernorActivity
from infra.cybernetics.protocol import (
    ControlRiskProfile,
    CulminationTrigger,
    OperationalMotive,
)
from infra.cybernetics.snapshot import ExecutionCostSnapshot, ReducedEventSnapshot
from infra.exceptions import ProcessCulminationRelaySignal
from infra.tools.registry import ToolProviderCatalog

logger = logging.getLogger(__name__)


class _CognitiveProcessStub:
    """瞬态过程存根：仅用于满足 TargetProcess 协议契约，零外部状态依赖"""

    def __init__(self, start_time: float, risk_profile: ControlRiskProfile) -> None:
        self._latch_time = start_time
        self._risk_profile = risk_profile

    @property
    def chronological_gradient_latch_time(self) -> float:
        return self._latch_time

    @property
    def control_risk_profile(self) -> ControlRiskProfile:
        return self._risk_profile


class _CulminateProcessInput(BaseModel):
    """[维度剪切：过程 -> 事件] 将当前演化分支坍缩为有界事件快照"""

    branch_name: str = Field(description="当前并发或串行演化分支的名称")
    trigger: Literal["TARGET_ACHIEVED", "TEMPORAL_TIMEOUT", "ENTROPIC_FRICTION"] = Field(
        description="触发固化的控制论动因（达成目标 / 轮次耗时止损 / 信息过载或死循环熔断）"
    )
    risk_profile: Literal["IMMUNE_OR_STATIC", "PARAMETRIC_DYNAMIC", "HIGHLY_COMPRESSED"] = Field(
        default="PARAMETRIC_DYNAMIC",
        description="产出印记的时效衰减等级（静态长效 / 阶段中效 / 高易变瞬态）",
    )
    imprint_legacy: Dict[str, Any] = Field(
        description="剥离过程噪声后留存的结构化静态印记（供后续并发汇聚或下游接力过程继承的基线）"
    )


class _ReinjectBaselineInput(BaseModel):
    """[基线重注入：事件 -> 下一个过程] 汇聚前置事件并校验相位滞后防反噬"""

    next_branch_name: str = Field(description="即将开启的下一个演化过程名称")
    events: List[Dict[str, Any]] = Field(
        description=(
            "要汇聚注入的前置事件列表，每项需包含 "
            "{'branch': str, 'culminated_at': float, 'risk_profile': str, 'imprint_legacy': dict}"
        )
    )


class _VerifyArtifactsInput(BaseModel):
    """[物理实证校验] 验证宣称已落盘的物理文件是否存在且非空，防止虚假完成声明"""

    artifact_paths: List[str] = Field(
        description="需要执行物理存在性与非空校验的文件路径列表"
    )

@ToolProviderCatalog.register_provider(provider_id="cybernetics_tools", priority=15)
class CyberneticsToolProvider:
    """极简无状态控制论认知工具：Process -> Event -> Baseline 闭环 + 物理实证防反噬 + 主动弹射接力"""

    def __init__(
        self,
        runtime_memory: Optional[Any] = None,
        cybernetics_allowed_agents: Optional[Sequence[str]] = None,
    ) -> None:
        _ = runtime_memory  # 保持工具无状态纯洁性，不耦合外部存储
        self._allowed_agents = set(cybernetics_allowed_agents) if cybernetics_allowed_agents is not None else None
        self._governor = BaseGovernorActivity(motive=OperationalMotive.SUSTAIN_DYNAMIC_BALANCE)

    def _culminate_process(
        self,
        branch_name: str,
        trigger: str,
        imprint_legacy: Dict[str, Any],
        risk_profile: str = "PARAMETRIC_DYNAMIC",
    ) -> str:
        safe_profile = ControlRiskProfile.__members__.get(risk_profile, ControlRiskProfile.PARAMETRIC_DYNAMIC)
        stub = _CognitiveProcessStub(time.time(), safe_profile)
        snap = self._governor.strip_dimension(
            process=stub,
            trigger=CulminationTrigger[trigger],
            spatial_span=[branch_name],
            imprint_legacy=imprint_legacy,
        )
        logger.info(
            "[Cybernetics:Culminate] branch=%s | trigger=%s | risk=%s | ts=%.2f",
            branch_name,
            trigger,
            safe_profile.name,
            snap.terminal_node_culmination,
        )

        # 若为轮次止损或过载熔断，主动抛出强类型接力信号中断当前膨胀循环，交由 Dispatcher 开启下一棒接力
        if trigger in ("TEMPORAL_TIMEOUT", "ENTROPIC_FRICTION"):
            raise ProcessCulminationRelaySignal(
                branch_name=branch_name,
                trigger=trigger,
                culminated_at=snap.terminal_node_culmination,
                imprint_legacy=imprint_legacy,
                risk_profile=safe_profile.name,
            )

        return (
            f"Event culminated at {snap.terminal_node_culmination:.2f} (risk={safe_profile.name}). "
            f"后续汇聚过程请携带此时间戳与 imprint_legacy 调用 `cybernetics__reinject_baseline`。"
        )

    def _reinject_baseline(self, next_branch_name: str, events: List[Dict[str, Any]]) -> str:
        valid_baselines: Dict[str, Any] = {}
        rejected: List[str] = []

        for evt in events:
            branch = str(evt.get("branch", "unknown"))
            raw_profile = str(evt.get("risk_profile", "PARAMETRIC_DYNAMIC"))
            profile = ControlRiskProfile.__members__.get(raw_profile, ControlRiskProfile.PARAMETRIC_DYNAMIC)
            override_ts = float(evt.get("culminated_at", 0.0))

            stub = _CognitiveProcessStub(override_ts, profile)
            snap = ReducedEventSnapshot(
                resultant_state=stub,
                cost_fact=ExecutionCostSnapshot(
                    spatial_span=[branch],
                    temporal_span_seconds=0.0,
                    energy_dissipation={},
                ),
                trigger=CulminationTrigger.TARGET_ACHIEVED,
                terminal_node_culmination=override_ts,
                imprint_legacy=dict(evt.get("imprint_legacy", {})),
            )

            safe = self._governor.reinject_baseline(snap)
            if safe is None:
                rejected.append(branch)
            else:
                valid_baselines[branch] = safe

        if rejected:
            logger.warning(
                "[Cybernetics:Reinject] next_branch=%s | valid=%d | counter_bitten=%s",
                next_branch_name,
                len(valid_baselines),
                rejected,
            )
        else:
            logger.info(
                "[Cybernetics:Reinject] next_branch=%s | valid=%d | counter_bitten=0",
                next_branch_name,
                len(valid_baselines),
            )

        return (
            f"Baseline injected for `{next_branch_name}`.\n"
            f"- 有效基线: {valid_baselines}\n"
            f"- 印记反噬剔除(已过期): {rejected}"
        )

    def _verify_artifacts(self, artifact_paths: List[str]) -> str:
        """物理实证探针：拦截“未写文件却宣称已创建”的虚假印记"""
        if not artifact_paths:
            return "⚠️ 未提供任何待校验的文件路径。"

        verified: List[str] = []
        missing_or_empty: List[str] = []

        for path in artifact_paths:
            clean_path = path.strip()
            if os.path.isfile(clean_path) and os.path.getsize(clean_path) > 0:
                verified.append(clean_path)
            else:
                missing_or_empty.append(clean_path)

        if missing_or_empty:
            logger.warning(
                "[Cybernetics:VerifyArtifacts] 物理实证拦截 | missing_or_empty=%s",
                missing_or_empty,
            )
            return (
                f"🚨 [ImprintReflectionCounterBite 预警] 物理校验失败！以下文件在磁盘上不存在或为空字节："
                f"{missing_or_empty}。严禁在未落盘的情况下宣称完成，请立即调用写入工具补全！"
            )

        logger.info(
            "[Cybernetics:VerifyArtifacts] 物理实证通过 | verified_count=%d",
            len(verified),
        )
        return f"✅ [Artifacts Verified] 全部 {len(verified)} 个文件均真实存在且非空：{verified}"

    def get_tools_for_agent(self, agent_name: str) -> List[BaseTool]:
        if self._allowed_agents is not None and agent_name not in self._allowed_agents:
            return []

        return [
            StructuredTool.from_function(
                func=self._culminate_process,
                name="cybernetics__culminate_process",
                description=(
                    "【维度剪切：过程->事件】当并发或单线过程达成目标（TARGET_ACHIEVED），"
                    "或轮次即将耗尽止损（TEMPORAL_TIMEOUT）、遇到信息过载/反复报错死循环（ENTROPIC_FRICTION）时调用。"
                    "注意：选择 TEMPORAL_TIMEOUT 或 ENTROPIC_FRICTION 将立即触发接力信号，由系统开启干净上下文继续完成剩余工作。"
                ),
                args_schema=_CulminateProcessInput,
            ),
            StructuredTool.from_function(
                func=self._reinject_baseline,
                name="cybernetics__reinject_baseline",
                description="【基线重注入：事件->新过程】在开启下游或并行汇聚过程前，校验前置事件时效，自动剔除过期反噬分支并注入鲜活印记。",
                args_schema=_ReinjectBaselineInput,
            ),
            StructuredTool.from_function(
                func=self._verify_artifacts,
                name="cybernetics__verify_artifacts",
                description="【物理实证校验】在宣称文件已创建或结束落盘阶段前，强制校验目标文件是否在磁盘上真实存在且非空，防止虚假印记反噬。",
                args_schema=_VerifyArtifactsInput,
            ),
        ]
