---
title: 运行时治理与持久化 状态迁移
type: submodule
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - infra/maintenance/session_gc.py:SessionGc
  - infra/maintenance/session_gc.py:GcReport
  - infra/maintenance/scheduler.py:GcScheduler
  - infra/checkpoint/registry.py:CheckpointBackendRegistry
  - infra/checkpoint/backends.py:open_memory_backend
  - infra/cybernetics/activity.py:resolve_risk_profile_name
confidence: medium
status: active
---

# 状态迁移：运行时治理与持久化

> 本子模块**没有单一业务对象的状态机**，但有三条真实存在的生命周期状态链：**会话目录回收生命周期**（GC）、**检查点连接生命周期**（lifespan）、**风险画像衰减梯度**（控制论）。三者状态字段互斥、判据全部来自「TTL + 画像 + 操作成败」，故合并成一篇列出，并逐条标注置信度。

## 状态定义

### 1.1 会话目录生命周期（`SessionGc` 视角）

| 状态 | 判定条件 | 证据 |
|---|---|---|
| `LIVE`（活跃） | 目录存在，且 `now - meta 时间戳 < 对应档 TTL` | `session_gc.py:_resolve_ttl` + `_load_meta` |
| `EXPIRED`（过期待回收） | 目录存在，且已超过对应 `risk_profile` 档 TTL | 同上 |
| `ARCHIVING`（归档中） | `EXPIRED` 后调用 `SessionArchiveRecorder.record(summary)` | `session_gc.py` docstring「归档失败即跳过删除」 |
| `DELETED`（已删除） | 归档成功 → 删整个会话目录 | `GcReport.sessions_deleted` |
| `SKIPPED`（本轮跳过） | 未过 TTL，或归档抛异常 | `GcReport.sessions_skipped` |

- 该状态**不是显式落盘字段**，而是每轮 `run()` 时由「TTL 比较 + 归档成败」**推导**出来的运行期判定（`confidence: medium`）。
- 合法组合约束：`DELETED` 必须满足「先 `ARCHIVING` 成功」；不存在「未归档即 `DELETED`」的合法路径（**R2 硬约束**）。

### 1.2 检查点连接生命周期（`lifespan` 视角）

| 状态 | 判定 | 证据 |
|---|---|---|
| `CLOSED` | 进程启动前 / lifespan 退出后 | `open_for()` 是 `async with` 上下文管理器 |
| `OPEN(sqlite)` | `lifespan` 内 `async with CheckpointBackendRegistry.open_for(cfg)`，`db_path.parent.mkdir(parents=True, exist_ok=True)` | `infra/checkpoint/backends.py` |
| `OPEN(memory)` | 同上但用 `MemorySaver()`，**进程重启即回到 `CLOSED` 且状态全丢** | `backends.py` docstring |
| `DEFERRED` | 图已编译但 saver 尚未打开（由 `DeferredCheckpointSaver` 代理） | `infra/checkpoint/deferred.py`（实现体未逐一核对，`confidence: medium`） |

### 1.3 风险画像衰减梯度（`ControlRiskProfile`）

| 状态 | 语义 | 基线 TTL |
|---|---|---|
| `IMMUNE_OR_STATIC` | 静态长效 | 最长（具体秒数见 `BASELINE_TTL_SECONDS` 表，本轮未逐值核对，`confidence: medium`） |
| `PARAMETRIC_DYNAMIC` | 阶段中效（**默认**） | 中 |
| `HIGHLY_COMPRESSED` | 高易变瞬态 | 最短 |

- 三者同时是 **GC TTL 档键**（`ttl_by_risk_profile: Mapping[str, int]`）与 **控制论基线 TTL 档键**（`BASELINE_TTL_SECONDS`），构成**双份消费**（见 [[repos/Langgraph/submodules/运行时治理与持久化/feature-coupling]]）。
- 非法值处理：`resolve_risk_profile_name()` 归一化；GC 侧 `_resolve_ttl()` 未命中则回落到 `default_risk_profile="PARAMETRIC_DYNAMIC"`（**静默回落**，见 R14）。

## 状态机图

```mermaid
stateDiagram-v2
    [*] --> LIVE: 会话目录创建（一轮会话开始写入 runtime_memory）
    LIVE --> EXPIRED: now - meta >= TTL(risk_profile)
    LIVE --> SKIPPED: 未过 TTL（本轮不动）
    EXPIRED --> ARCHIVING: SessionGc 调 SessionArchiveRecorder.record(summary)
    ARCHIVING --> DELETED: 归档成功 → 删除整目录 + 累计 bytes_freed
    ARCHIVING --> SKIPPED: 归档抛异常（R2：绝不先删后记）
    DELETED --> [*]
    SKIPPED --> LIVE: 下一轮 run() 重新判定

    state "检查点连接（并行生命线）" as CP {
        [*] --> CLOSED
        CLOSED --> DEFERRED: 图编译期用 DeferredCheckpointSaver 占位
        DEFERRED --> OPEN: lifespan 内 async with open_for(cfg)
        OPEN --> CLOSED: lifespan 退出，连接关闭
    }
```

## 迁移规则

| 从 | 到 | 触发条件 | 动作 |
|---|---|---|---|
| `LIVE` | `EXPIRED` | `now - 会话元数据时间戳 >= ttl_by_risk_profile[profile]` | 进入归档判定；`sessions_scanned` 计数 |
| `LIVE` | `SKIPPED` | 未过 TTL | 无动作，`sessions_skipped += 1` |
| `EXPIRED` | `ARCHIVING` | GC 调用 `SessionArchiveRecorder.record(summary)` | 组装摘要（含 `GcReport` 字段） |
| `ARCHIVING` | `DELETED` | 归档调用**未抛异常** | 删除整会话目录；`bytes_freed` 累加；`checkpoints_deleted` 计 DAG 卡片 |
| `ARCHIVING` | `SKIPPED` | 归档抛异常 | **跳过删除**（R2）；`sessions_skipped += 1` |
| 会话内 DAG 卡片 | 单独过期 | 卡 frontmatter/meta 命中 `dag_checkpoint_step` 档且超时 | `DAG_TOPIC_PREFIX="dag_checkpoint:step_"` 前缀匹配后单删 |
| `CLOSED` | `DEFERRED` | 图编译时注入 `DeferredCheckpointSaver` | 代理占位，不建立连接 |
| `DEFERRED` | `OPEN` | `lifespan` 内进入 `async with CheckpointBackendRegistry.open_for(cfg)` | 按 `opener_params()` 裁剪参数并调 opener |
| `OPEN` | `CLOSED` | `lifespan` 退出 / 进程结束 | 关闭连接（`memory` 后端的全部状态同时丢失） |
| `PARAMETRIC_DYNAMIC` | 任一档 | 会话/事件显式声明 `risk_profile` | `resolve_risk_profile_name()` 归一化后同时改基线 TTL 与 GC TTL |

## 迁移优先级与冲突

1. **归档失败 > TTL 到期**：即使 TTL 已到期，只要归档失败就必须停在 `SKIPPED` 且**保留目录**（R2）。这是唯一「到期但不删」的合法情形。
2. **未过 TTL > 归档**：`LIVE` 状态直接进 `SKIPPED`，不触发任何归档调用（避免无意义归档噪声）。
3. **整目录删除 vs DAG 卡片单独过期**：DAG 检查点卡片按其自有 TTL 键（`dag_checkpoint_step`）**先于**目录整体过期；一旦目录整体删除，其中的卡片随之消失（`confidence: medium`，依据两个常量的存在与 `checkpoints_deleted` 字段）。
4. **`risk_profile` 静默回落优先级**：`ttl_by_risk_profile` 键名未命中 → 回落 `default_risk_profile` → 再未命中则整个 TTL 判定可能退化（本轮未读到 `_iter_session_dirs` 之后逻辑，`confidence: medium`）。
5. **`lifespan` 顺序冲突**：检查点连接与 `GcScheduler` 同在 `lifespan` 起停；若 GC 先于检查点连接关闭执行，则可能删掉仍被挂起的 DAG 卡片 → 恢复失败（**建议在 deep-dive 阶段核实起停顺序**，`confidence: medium`）。

相关页面：[[repos/Langgraph/submodules/运行时治理与持久化/overview]] · [[repos/Langgraph/submodules/运行时治理与持久化/constrains]] · [[repos/Langgraph/submodules/运行时治理与持久化/data-models]] · [[repos/Langgraph/candidate-flow]]
