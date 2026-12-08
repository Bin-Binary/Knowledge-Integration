---
title: infra 资源消耗画像
type: resource-analysis
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - doc:SPEC.md §3.1 backends 受控后端
  - doc:SPEC.md §3.3 DeepAgent 运行时
  - doc:README.md §核心模块解析
  - code:infra/backends/sandbox.py（超时/截断常量）
  - code:infra/vector/local_embedder.py（bge-small-zh-v1.5）
confidence: medium
status: active
---

## Resource Analysis 代码仓模块资源占用分析
## 文档目标
梳理 `infra` 的**外部输入资源**、**核心关注资源**与**瓶颈**，为并发与成本预算提供依据。数值取 SPEC/README 常量与结构推断，未 profiling 者标「(低置信度)」；与文档冲突处以代码为准。

# 1 全量外部输入资源 External Input
## 1.1 网络类外部输入

| 资源标识 | 来源方 | 数据格式 | 调用模块/接口 | 输入量级特征 |
|---|---|---|---|---|
| LLM Chat Completions | 主/备大模型（含内网网关） | JSON / SSE 流 | `adapters.py`、`ResilientChatModel.awrap_model_call` | 每轮 1 次，长上下文可达数十 K token（低置信度） |
| MCP 工具调用 | 远程 MCP 服务（stdio/sse/streamable_http） | JSON-RPC | `mcp/client_manager.py` | 按需调用，单服务失败降级跳过 |

## 1.2 存储文件类外部输入

| 文件路径/存储Key | 存储介质 | 读取方式 | 消费模块 | 文件大小区间 |
|---|---|---|---|---|
| 工作区源码/知识库文件 | 本地磁盘 | 按需 `read`/`grep`/`glob` | `backends/filesystem.py` | 单文件 KB~MB，GBK 混编走 `encoding_fallback`（低置信度） |
| `AGENTS.md` 环境契约 | 本地磁盘 | 编译期一次读取 + 变量渲染 | `deepagent/subagents.py` | <10KB |
| `skills/*/SKILL.md` | 本地磁盘 | 渐进式披露 | `skills/catalog_loader.py` | KB 级 |
| `integration.json` | 本地磁盘 | 启动期解析 | `skills/catalog_loader.py` | KB 级 |

## 1.3 环境&配置输入

| 变量/配置Key | 作用模块 | 数据类型 | 变更影响范围 |
|---|---|---|---|
| `PYTHONUTF8=1` | 包门面 | 字符串 | 进程级编码，全平台文件读写 |
| `shell_timeout_sec` | 沙箱子进程 | 浮点 | 单次 `execute` 时长上限，决定挂死风险 |
| `allowed_roots` | 路径守卫 | 路径元组 | 全后端可见范围 |

## 1.4 消息队列/定时事件输入

| Topic/事件 | 消息体结构 | 消费模块 | 单次批量条数 |
|---|---|---|---|
| 平台 `RouteContext` / 用户请求 | 路由上下文 + 会话标识 | `DeepAgentWorkerRunner.run` | 1 请求 |
| 子智能体 `task()` 派发 | 子任务指令 | `deepagent/subagents.py` | 并发多路（低置信度） |

# 2 模块核心关注资源 Focus Resource
## 2.1 外部数据库/向量库资源（Qdrant）

| 模块名称 | 数据集合 | 操作类型 | 核心行为 | 单次执行开销 | 资源优先级 |
|---|---|---|---|---|---|
| `vector/qdrant_store.py` | 知识向量集合 | 读/写 | COSINE 距离检索、条件字典转 Filter | 网络 RTT + 单批 top-k（低置信度） | 高 |

**瓶颈汇总**：远程 Qdrant 无本地缓存层，网络抖动直接拖慢检索（低置信度）。

## 2.2 缓存资源
本仓无 Redis/内存缓存组件；技能目录与工具元数据在 `ToolProviderCatalog` 构建期一次性载入并常驻进程，等价于"进程内静态缓存"，无需过期策略。

## 2.3 本地硬件资源
### 内存占用
- 常驻：工具注册表（Provider 反射实例化）、技能目录元数据、`StateBackend`（`ephemeral`）临时草稿、嵌入模型 `BAAI/bge-small-zh-v1.5`（权重百 MB 级，低置信度）。
- 峰值：并发子智能体各自的轨迹状态叠加（低置信度）。
### 磁盘IO
- 高频：`local_sandbox` 下每次工具调用触达真实文件系统；`wiki_restricted` 写入集中 `debug/**`；`ephemeral` 零磁盘副作用。
### CPU消耗
- 嵌入向量化、`grep`/`glob` 全目录正则、上下文折叠摘要生成（若走 LLM 则转为 token 成本）。

## 2.4 第三方网络资源（外部API/第三方服务）

| 第三方服务 | 调用接口 | 网络开销 | 超时阈值 | 并发限制 |
|---|---|---|---|---|
| 沙箱子进程（本地） | `execute`（bash / `chcp 65001`） | 进程创建 + 命令执行 | **60s 熔断**（脚本 **300s**） | 输出 **24000 字符截断**，`stdin=DEVNULL` |
| 技能脚本 | `<skill>__<script>` | 子进程 | 300s | `--kb-root` 自动注入 |
| 大模型主/备 | `BaseChatModel.invoke/ainvoke` | 高（token 计费） | 受 SDK/网关默认 | 无内置并发闸门（低置信度） |
| MCP 连接池 | stdio/sse/streamable_http | 中 | 单服务失败降级 | 按权限过滤工具列表 |

# 3 资源开销与瓶颈汇总
## 3.1 单场景资源峰值开销汇总

| 场景 | 峰值内存 | 主要 IO | 网络请求数 | 主要瓶颈资源 |
|---|---|---|---|---|
| 深度源码分析（多文件） | 轨迹累积 | 文件读 N 次 | LLM × 文件数 | LLM token 与上下文窗口 |
| `local_sandbox` 构建/测试 | 子进程叠加 | 磁盘读写 | 0 | 子进程时长、24K 输出截断丢信息 |
| 知识检索入库 | 嵌入模型常驻 | Qdrant 读写 | Qdrant RTT + 嵌入推理 | 嵌入 CPU、Qdrant 网络 |

## 3.2 全局资源风险点
1. **重试放大效应**：最坏链路为"瞬态 400 原地重发 1 次 → 切备用模型再跑 → 备用再重发 1 次"，LLM 调用量与 token 成本最高放大 **3×**，对 429 限流极敏感。
2. **并发放大**：主智能体 + 多个命名空间子智能体共享同一模型与后端；`recursion_limit=80/120` 意味单任务最坏百级 LLM 轮次，并发时 QPS 与内存峰值叠加（低置信度）。
3. **上下文膨胀**：关闭 `enable_in_task_compaction` 后早期长 `ToolMessage` 不折叠，token 成本与超窗失败率陡增。
4. **输出截断静默丢数据**：24000 字符截断使长日志/大文件读取不完整，Agent 复盘易误判（有意取舍）。
5. **子进程挂死泄漏**：绕过沙箱裸 shell 会失去 60s 熔断与 `stdin=DEVNULL`，形成不可回收进程与文件描述符泄漏。
6. **无限流外部依赖**：LLM 与 Qdrant 均无内置并发闸门，高并发下易打满下游（低置信度）。

## 关联页面
- 硬约束与超限处理 → [[repos/infra/constraints]]
- 超时/截断/折叠可配置项 → [[repos/infra/specifications]]
- 分层与依赖 → [[repos/infra/architecture]]
