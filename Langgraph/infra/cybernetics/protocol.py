# infra/cybernetics/protocol.py
from __future__ import annotations

from enum import Enum, auto
from typing import Any, Dict, Optional, Protocol, runtime_checkable


class OperationalMotive(Enum):
    """
    [Activity ➔ Agentive Intent ➔ 2. Operational Motive]
    主动调控活动（Governor Activity）的能动意图枚举：区分一阶纠行为与二阶纠规则两类控制论模式。
    """

    SUSTAIN_DYNAMIC_BALANCE = auto()
    """
    维持动态稳态（负反馈调节）：
    无特定终极业务终点，持续监控并抵消系统自然演化中的熵增、上下文膨胀与状态漂移，
    确保系统保持在安全阈值内（对应调度背压限流、超长产物降维拦截、过期基线熔断、后台记忆整理等守护型活动）。
    """

    REALIZE_AN_INTENTION = auto()
    """
    实现特定目标意图（目标驱动收敛）：
    受外部明确任务目标驱动，主动拆解蓝图、调度资源并执行失败塑性校准，
    直至客观状态收敛到预期终态并收口交卷。
    """

    REVISE_RULES = auto()
    """
    修订判定规则（二阶自指调控）：
    受控对象不是单次行为，而是判定规则本身（框架槽位、参数基线、准入标准）。
    该动机只允许重注入数据基线，严禁把标准基线回灌为下一轮基准，
    否则判定尺度会随轮次自我滑坡（二阶失控）。
    """

class ControlRiskProfile(Enum):
    """
    [Process ➔ Temporal Topology ➔ 1. Open Horizon]
    基于地平线压缩程度映射连续演化过程的结构性风险等级。
    """

    IMMUNE_OR_STATIC = auto()     # 低漂移静态资产（如归档源码、静态配置，有效期长）
    PARAMETRIC_DYNAMIC = auto()   # 中漂移参数化动态过程（如单轮会话中的计划、中间探索产物）
    HIGHLY_COMPRESSED = auto()    # 高压缩高易变状态（如实时系统环境、并发在途锁，极易过期）


DEFAULT_RISK_PROFILE_NAME: str = ControlRiskProfile.PARAMETRIC_DYNAMIC.name
"""风险档位默认名称的唯一来源：所有模块必须从此处导入，严禁各自硬编码字符串副本"""


class CulminationTrigger(Enum):
    """强制开放演化过程（Open Process）坍缩为有界事件（Reduced Event）的触发器"""

    TARGET_ACHIEVED = auto()     # 达成预期子目标
    TEMPORAL_TIMEOUT = auto()    # 物理时间窗口或轮次耗尽
    ENTROPIC_FRICTION = auto()   # 异常或过程暴政强制截断


@runtime_checkable
class TargetProcess(Protocol):
    """
    [# Process]: 随时间连续渐进演化的状态流（任何业务对象只需具备以下两个只读属性即自动满足契约）
    """

    @property
    def chronological_gradient_latch_time(self) -> float:
        """最近一次捕获并锁存该过程状态的 Unix 时间戳"""
        ...

    @property
    def control_risk_profile(self) -> ControlRiskProfile:
        """该演化过程的时效风险等级"""
        ...


@runtime_checkable
class ReducedEvent(Protocol):
    """
    [# Event]: 时空坐标系中的有界切片，强调阶段性收敛结果与横截面状态。
    """

    @property
    def terminal_node_culmination(self) -> float:
        ...

    @property
    def resultant_state(self) -> Any:
        ...

    @property
    def imprint_legacy(self) -> Dict[str, Any]:
        ...

@runtime_checkable
class GovernorActivity(Protocol):
    """
    [# Activity]: 拥有绝对控制权威的主动调控活动（施动者）。
    负责持续监控外部环境、设定临界阈值，将无意识演化的 TargetProcess 强制截断为 ReducedEvent，
    并将静态残余（imprint_legacy）重注入为下一周期的反馈基准线。
    """

    @property
    def operational_motive(self) -> OperationalMotive:
        """[Agentive Intent ➔ 2. Operational Motive]: 当前调控活动的驱动动机"""
        ...

    def strip_dimension(
        self,
        process: TargetProcess,
        *,
        trigger: CulminationTrigger = CulminationTrigger.TARGET_ACHIEVED,
    ) -> ReducedEvent:
        """[Phase Transitions ➔ 2. Dimension Stripping]: 强制截断并坍缩开放过程为有界事件快照"""
        ...

    def reinject_baseline(
        self,
        event: ReducedEvent,
    ) -> Optional[Dict[str, Any]]:
        """[Phase Transitions ➔ 3. Baseline Re-injection]: 校验时效梯度并提取安全的静态残余作为新基准线"""
        ...

class PathologicalFailure(Exception):
    """控制论控制环病理失效基类"""


class ImprintReflectionCounterBite(PathologicalFailure):
    """[病理失效 1 ➔ 印记反噬]：误将过时的历史记忆或旧版计划当成鲜活状态导致死锁或逻辑错乱"""


class ProcessTyrannyInundation(PathologicalFailure):
    """[病理失效 2 ➔ 过程暴政淹没]：下游并发过程产生的信息流速或异常超出控制中枢消化上限"""