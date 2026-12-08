---
title: 工具、技能与 MCP 扩展 · 状态迁移
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/tools/registry.py
  - sources/infra/skills/skill_loader.py
  - sources/infra/mcp/client_manager.py
confidence: medium
status: active
---

# 状态迁移规则

结论先行：本子模块有两个生命周期——**工具集装配**（启动期，一次性）与 **MCP 连接**（长期，可降级）。技能装载嵌在装配期内部。

## 生命周期 A：工具集装配

| 状态 | 语义 |
|---|---|
| `DISCOVERING` | 扫描 `DEFAULT_TOOL_PACKAGES` 等包，收集候选工具 |
| `REGISTERED` | 候选工具登记入库（含来源标记） |
| `RESOLVED` | 完成同名冲突裁决与优先级排序 |
| `FILTERED` | 应用白名单/标签/子智能体只读过滤 |
| `INJECTED` | 完成运行期依赖注入（backend、配置） |
| `READY`（终态） | 可供 agent 装配 |

```mermaid
stateDiagram-v2
    [*] --> DISCOVERING
    DISCOVERING --> REGISTERED: 收集候选
    REGISTERED --> RESOLVED: 冲突裁决
    RESOLVED --> FILTERED: 可见性裁剪
    FILTERED --> INJECTED: 依赖注入
    INJECTED --> READY
```

规则：`FILTERED` 之后不允许再新增工具（否则过滤失效）；`INJECTED` 之前不允许执行工具（依赖不满足）。

## 生命周期 B：技能装载

| 状态 | 转换 |
|---|---|
| `SKILL_FOUND` | 在技能根目录发现 `SKILL.md` |
| `PARSED` | frontmatter 与正文解析成功 |
| `VALIDATED` | 必需元数据齐全、关联文件存在 |
| `LOADED` | 进入 catalog 索引，可被注入或包装成工具 |
| `INVALID`（终态） | 缺必填元数据 → 记录并跳过，不阻断其他技能 |

## 生命周期 C：MCP 连接

| 状态 | 语义 | 转换条件 |
|---|---|---|
| `DISCONNECTED` | 尚未建连 | 初始 |
| `CONNECTING` | 建立连接 / 启动子进程 | 配置就绪 |
| `READY` | 可列举与调用工具 | 握手成功 |
| `DEGRADED` | 连接失败但装配继续，该源工具不出现 | 超时/握手失败 |
| `CLOSED`（终态） | 显式关闭 | 进程退出/显式释放 |

规则：`DEGRADED` 是**合法终态**，不得升级为装配失败；重连次数有限，避免启动期长时间挂起。

## 与其他状态机的接缝

- 工具执行期状态见 [[repos/infra/submodules/横切中间件链/state-transition]]（准入 → 洗白 → 执行 → 裁剪）。
- 装配期整体状态见 [[repos/infra/submodules/DeepAgent运行时装配/state-transition]]。
