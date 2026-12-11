# `infra/cybernetics` — 控制论控制环治理底座与可拔插切面体系

## 1. 架构定位与核心设计原则

`infra/cybernetics` 是平台跨层通用的**控制论稳态治理基础设施（Aspect-Oriented Control Layer）**。它形式化定义了控制论三元图式（`# Activity`、`# Process`、`# Event`）的运行时协议与病理失效护栏，驻留于**宏观编排骨架与跨层交界处**，用于抑制多智能体并发演化中的上下文熵增、时效漂移与过度耗散。

### 核心设计原则
* **三元契约严格对齐**：显式划分主动调控活动（`GovernorActivity`）、受控开放过程（`TargetProcess`）与有界冻结事件（`ReducedEvent`），构建“监控 ➔ 拦截 ➔ 固化 ➔ 演化”闭环。
* **零侵入结构化协议（Duck Typing）**：业务领域模型（如 `ExecutionPlan`、`StepArtifact`）无需继承任何基类，只需暴露时间锁存戳与风险等级属性即自动满足 `TargetProcess` 契约。
* **同步/异步双模透明**：通过统一调用帧（`CyberneticCallContext`）与 `@governed_by` 装饰器自动适配同步函数与 `async/await` 协程，消除双模重复包装代码。
* **切面插件化自发现**：治理规则收拢至 `infra/cybernetics/hooks/` 子包，通过 `CyberneticHookRegistry` 按管线按需组合，横向新增护栏零核心代码修改。

---

## 2. 目录结构

```text
infra/cybernetics/
├── README.md            # 本文档：控制论三元模型、数据流向、API 契约与插件扩展指南
├── __init__.py          # 统一门面出口（导出协议、基类、快照与装饰器）
├── protocol.py          # 三元协议（GovernorActivity / TargetProcess / ReducedEvent）、动机枚举与病理异常
├── snapshot.py          # 物理耗散代价快照 ExecutionCostSnapshot 与泛化冻结快照 ReducedEventSnapshot[T]
├── activity.py          # BaseGovernorActivity 标准调控主权实现基类与默认时效阈值
├── pipeline.py          # 统一控制帧执行器、@governed_by 管线装饰器与快捷语义别名
└── hooks/               # 可拔插控制论切面插件包
    ├── __init__.py      # 自动扫描加载同包切面模块触发 @register
    ├── registry.py      # CyberneticHookRegistry + CyberneticCallContext + CyberneticHook 基类
    ├── baseline.py      # [插件 1] BaselineReinjectionHook（防印记反噬时间梯度校验）
    └── stripping.py     # [插件 2] DimensionStrippingHook（开放过程坍缩冻结与过程暴政拦截）
```

---

## 3. 控制论三元闭环与架构边界

### 3.1 辖区边界声明
* **不介入外环主图常规流水线**：单轮意图识别、轻量路由与常规单步直通执行由 `MasterGraph` 自身生命周期管理，本底座不施加额外控制开销。
* **聚焦内环复杂编排交界处**：在多步 DAG 规划（`Governor`）、并发战术派发（`Dispatcher`）与原子执行器（`Worker`）交接处生效，实现**关键阈值降维**与**反馈基准线重注入**。

### 3.2 三元控制环流转图

```mermaid
flowchart LR
    subgraph Activity ["主动调控活动 (# Activity · GovernorActivity)"]
        Gov["BaseGovernorActivity / @governed_by<br/>(Motives: SUSTAIN_BALANCE / REALIZE_INTENTION)"]
    end

    subgraph Process ["受控开放过程 (# Process · TargetProcess)"]
        Proc["ExecutionPlan / Step Execution Stream<br/>(携带 latch_time 与 ControlRiskProfile)"]
    end

    subgraph Event ["有界冻结事件 (# Event · ReducedEventSnapshot)"]
        Snap["Immutable ReducedEventSnapshot[T]<br/>(ExecutionCostSnapshot + imprint_legacy)"]
    end

    Gov -- "1. Monitor & Intercept<br/>(设定轮次与阈值边界)" --> Proc
    Proc -- "2. Dimension Stripping<br/>(reach threshold ➔ 强制坍缩冻结)" --> Snap
    Snap -- "3. Baseline Re-injection<br/>(校验 phase_lag ➔ 注入静态残余新基线)" --> Gov
```

---

## 4. 核心模块、契约与病理护栏详解

### 4.1 三元核心协议（`infra/cybernetics/protocol.py`）

| 协议 / 枚举 | 控制论图式映射 | 核心职责与关键成员 |
| :--- | :--- | :--- |
| **`OperationalMotive`** | `# Activity ➔ Agentive Intent` | 区分调控动机：<br>• `SUSTAIN_DYNAMIC_BALANCE`（维持动态稳态，如限流、降维、过期熔断）<br>• `REALIZE_AN_INTENTION`（实现特定目标意图，如规划收敛与重规划） |
| **`GovernorActivity`** | `# Activity`（主动调控者） | 拥有控制主权的施动者契约，定义 `operational_motive`、`strip_dimension()` 与 `reinject_baseline()`。 |
| **`TargetProcess`** | `# Process`（受控开放过程） | 结构化协议，要求资产暴露 `chronological_gradient_latch_time`（锁存戳）与 `control_risk_profile`。 |
| **`ReducedEvent`** | `# Event`（有界冻结快照） | 时空横截面契约，暴露 `terminal_node_culmination`、`resultant_state` 与 `imprint_legacy`。 |
| **`ControlRiskProfile`** | `# Process ➔ Temporal Topology` | 过程时效风险分级：`IMMUNE_OR_STATIC`（24h）、`PARAMETRIC_DYNAMIC`（30m）、`HIGHLY_COMPRESSED`（60s）。 |

### 4.2 两大病理失效与内置切面护栏（`infra/cybernetics/hooks/`）

| 病理异常类 | 触发诱因 | 内置插件护栏 | 工程处置机制 |
| :--- | :--- | :--- | :--- |
| **`ImprintReflectionCounterBite`**<br>*(印记反噬)* | 误将过时的历史记忆或旧版计划当成鲜活状态，导致死锁或逻辑错乱。 | `BaselineReinjectionHook`<br>(`"baseline_reinjection"`) | 校验 `now - latch_time > max_allowed_lag`；超限则记录告警、触发回调并**短路返回 `None`**，强制解锁丢弃旧基线以恢复系统塑性。 |
| **`ProcessTyrannyInundation`**<br>*(过程暴政淹没)* | 下游并发过程产生的信息流速或异常超出控制中枢消化上限。 | `DimensionStrippingHook`<br>(`"dimension_stripping"`) | 强制截断开放过程，计算时空耗散代价（`ExecutionCostSnapshot`）并冻结为 `ReducedEventSnapshot`；捕获过载异常包装为 `ProcessTyrannyInundation`（透传 `GraphInterrupt`）。 |

---

## 5. 横向扩展指南：如何新增一个控制论切面插件

新增控制论治理规则（例如：**并发熵增背压检查**或**耗散预算熔断**）只需 **2 个步骤**，无需修改 `pipeline.py` 或业务调用方代码：

### 步骤 1：在 `infra/cybernetics/hooks/` 下新建插件模块
创建 `infra/cybernetics/hooks/budget_guard.py`：

```python
from __future__ import annotations

from infra.cybernetics.hooks.registry import (
    CyberneticCallContext,
    CyberneticHook,
    CyberneticHookRegistry,
)
from infra.cybernetics.protocol import ProcessTyrannyInundation


@CyberneticHookRegistry.register("energy_budget_guard")
class EnergyBudgetGuardHook(CyberneticHook):
    """校验传入的耗散预算是否超出单步安全上限"""

    def __init__(self, max_tokens: int = 32000) -> None:
        self._max_tokens = max_tokens

    def before_call(self, ctx: CyberneticCallContext) -> None:
        used_tokens = ctx.control_meta.get("hardware_metrics", {}).get("tokens", 0)
        if used_tokens > self._max_tokens:
            raise ProcessTyrannyInundation(
                f"算力耗散超限: used={used_tokens} > max={self._max_tokens}"
            )
```

### 步骤 2：在业务方法上按名称组合挂载
```python
from infra.cybernetics import governed_by

class MyPlanDispatcher:
    @governed_by(
        "energy_budget_guard",
        "dimension_stripping",
        hook_options={"energy_budget_guard": {"max_tokens": 16000}},
    )
    async def finalize_step(self, process_asset: TargetProcess, output: str) -> str:
        return output
```

---

## 6. 快速接入示例

### 方式 A：声明式 AOP 切面挂载（推荐，零类继承耦合）
```python
from infra.cybernetics import (
    ControlRiskProfile,
    CulminationTrigger,
    TargetProcess,
    baseline_reinjection_phase,
    dimension_stripping_phase,
)

class PlanService:
    @baseline_reinjection_phase(
        custom_risk_thresholds={ControlRiskProfile.HIGHLY_COMPRESSED: 30.0}
    )
    async def fetch_valid_plan(self, session_id: str) -> Optional[TargetProcess]:
        ...

    @dimension_stripping_phase(default_trigger=CulminationTrigger.TARGET_ACHIEVED)
    async def seal_step_execution(self, plan_proc: TargetProcess, raw_result: str) -> str:
        # 返回值将自动被冻结包装为 ReducedEventSnapshot[str]，附带 ExecutionCostSnapshot
        return raw_result
```

### 方式 B：显式继承/组合 `BaseGovernorActivity`（赋予编排器原生调控主权）
```python
from infra.cybernetics import BaseGovernorActivity, OperationalMotive

class PlanGovernor(BaseGovernorActivity):
    def __init__(self) -> None:
        super().__init__(motive=OperationalMotive.REALIZE_AN_INTENTION)

    def checkpoint(self, plan_proc: TargetProcess, summary: str):
        # 显式剪切开放过程并沉淀静态残余 imprint_legacy
        snapshot = self.strip_dimension(
            plan_proc,
            spatial_span=["orchestrator", "dispatcher"],
            imprint_legacy={"summary": summary},
        )
        # 下一轮重注入前自动执行时效梯度校验
        return self.reinject_baseline(snapshot)
```
