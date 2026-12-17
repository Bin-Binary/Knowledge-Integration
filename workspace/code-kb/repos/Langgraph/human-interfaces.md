---
title: Langgraph 人机接口
type: human-interfaces
created: 2026-12-17
updated: 2026-12-17
repo: Langgraph
sources:
  - repos/Langgraph/infra/budget/policy_compiler.py:main()
  - repos/Langgraph/tests/bench_limit_baseline.py
  - repos/Langgraph/main.py:start_server()
  - repos/Langgraph/api/server.py
  - repos/Langgraph/api/ops_router.py
  - repos/Langgraph/api/middlewares.py
  - repos/Langgraph/infra/tools/git_tools.py
  - repos/Langgraph/infra/observability/core.py
  - repos/Langgraph/config/system_config.py
  - repos/Langgraph/config/.env
  - repos/Langgraph/components/reflection/budget_miner.py
  - docs/reports/长程任务分析报告1.md
  - docs/spec/Large_Log_Analysis_Spec.md
confidence: medium
status: active
---

# Langgraph 人机接口

> 本仓是**纯 Python 服务型 Agent**（FastAPI + LangGraph），人机面不是设备配置 CLI，而是四层：**① 离线 CLI（1 处业务 argparse 入口）② 进程启动入口（uvicorn）③ 环境变量与非交互约定 ④ HTTP / SSE 运维观测面**。仓库内显式 `argparse` 入口仅 2 处（业务 1 处 + 测试压测 1 处），**未发现 MIB/SNMP、YANG/NETCONF、CMO 宏类接口**。

## CLI

| 命令 | 参数 | 处理入口 | 作用 | 风险 |
|---|---|---|---|---|
| `policy_compiler`（argparse 入口，调用形式未取证） | `--vault-root`（**必填**） | `infra/budget/policy_compiler.py:main()` | 指定 wiki vault 根目录（`20_wiki` 所在层），决定预算卡扫描起点 | 路径写错 → 扫不到卡片，退化输出全 level_2 种子（静默，不报错） |
| 同上 | `--catalog`（**必填**） | `infra/budget/policy_compiler.py:main()` | 指定 `task_type_catalog.json`，决定预算键的 `task_type` 全集 | 目录与实际 `task_type` 不一致 → 生成种子缺少档位键 |
| 同上 | `--output`（**必填**） | `infra/budget/policy_compiler.py:main()` | 把 wiki 预算卡回编译出的冷启动种子 JSON（D11）写盘 | **直接覆盖**目标种子文件（如 `config/budget_policy.json`），本仓未见备份/`--dry-run` 机制 |
| 同上 | `--policy-version`（默认 `v1`） | `infra/budget/policy_compiler.py:main()` | 写入种子的 `policy_version`，用于口径追溯 | 手工传错版本 → 新旧种子口径混用，解析结果不可复现 |
| 同上 | `--min-confidence`（默认 `0.7`） | `infra/budget/policy_compiler.py:main()` | 预算卡升格置信度门禁 | 调低即把低样本卡片升为权威源，全局默认预算被固化 |
| 同上 | `--min-sample-size`（默认 `20`） | `infra/budget/policy_compiler.py:main()` | 预算卡升格样本量门禁 | 同上；当前 debug 卡 `sample_size=4` 即被此门禁挡在权威源之外 |
| 同上 | `--stages`（默认 `gold,release,debug`） | `infra/budget/policy_compiler.py:main()` | 预算卡成熟度层来源白名单（对应 `DEFAULT_STAGES`） | 追加草稿层 → 未过门禁卡片参与解析 |
| 同上 | `--layer`（默认 `DEFAULT_LAYER`） | `infra/budget/policy_compiler.py:main()` | 输出种子所属层标记 | 层标记写错 → 运行期回退链判定异常（未取证到消费点，低置信度） |
| `bench_limit_baseline`（测试用压测脚本） | 基准压测参数（具体参数名未取证） | `tests/bench_limit_baseline.py` | 基准上限压测，验证预算/递归上限口径 | 仅测试用途，不应进入生产链路 |
| 进程启动入口（非 argparse，宿主脚本） | 无（读 `AGENT_CONFIG_PATH` 与环境变量） | `main.py:start_server()` | 启动 uvicorn 服务（默认 `ServerConfig.port=8000`）；Windows 宿主脚本强制 `PYTHONUTF8=1` | 未设 `PYTHONUTF8=1` 时中文日志/中文路径在 GBK 控制台可能乱码或编码异常 |

### 环境变量（人机配置面）

| 变量 | 读取方 | 默认/注入值 | 作用 | 风险 |
|---|---|---|---|---|
| `AGENT_CONFIG_PATH` | 配置加载 | 默认 `config/agent_settings.json` | 单一配置入口定位 | 指向不存在的文件 → 启动期配置解析失败（具体异常类型未取证） |
| `PYTHONUTF8` | 宿主启动脚本 | `1`（强制） | 统一 UTF-8，避免中文路径/日志编码问题 | 未生效时中文输出异常 |
| `GIT_EXECUTABLE` / `GIT_BIN` | `infra/tools/git_tools.py` | 未设时用 `shutil.which("git")` 探测 | 指定 git 可执行文件（优先于自动探测） | 指向错误二进制 → 全部 git 工具调用失败 |
| `GIT_TERMINAL_PROMPT` | `infra/tools/git_tools.py` | `0`（强制注入） | 禁交互式终端凭据提示 | 不注入 → 无 TTY 环境挂死等待输入 |
| `GCM_INTERACTIVE` | `infra/tools/git_tools.py` | `never`（强制注入） | 禁 Git Credential Manager 交互弹窗 | 同上 |
| `GIT_ASKPASS` / `SSH_ASKPASS` | `infra/tools/git_tools.py` | `""`（强制置空） | 屏蔽外部凭据问答程序 | 置空后依赖预置凭据，缺失即 git 操作失败 |
| `OPENAI_API_KEY` / `OPENAI_BASE_URL` | `config/system_config.py` | **仅补空，不覆盖显式配置值** | 补齐 LLM 凭据与接入点 | 配置里已有的值优先，运维改环境变量可能"改了不生效" |
| `.env`（`config/.env`、仓库根 `.env`） | 应用级密钥/开关 | 内容**未取证**（命中安全规则 `.env` 拒读，仅登记存在性） | 存放密钥与开关 | 键值清单未知 → 运维变更前必须先人工确认，禁止从知识库反推 |

## MIB / SNMP

> **未发现出处（confidence: low）**：本仓无 `.mib` 文件、无 SNMP agent 依赖、无 OID 对象定义；观测能力全部由 HTTP 接口（`/v1/ops/observability/*`）与日志文件提供。故本节不列对象表，仅留存"不存在"的证据结论，避免下游误判为遗漏。

## YANG

> **未发现出处（confidence: low）**：无 YANG 模型文件、无 NETCONF/RESTCONF 端点、无 `CMO_*` 宏定义。配置面为 JSON 配置文件 + JSON 目录（见 [[repos/Langgraph/specifications]]），非 YANG 建模。

## 运维操作约束

| 约束 | 内容 | 出处 | 误操作后果 |
|---|---|---|---|
| 权限：push 需审批 | `_REQUIRE_APPROVAL_FOR_PUSH=True`，git push 为受控高危操作，需人工确认 | `infra/tools/git_tools.py` | 无审批即越权推送远端 |
| 权限：HTTP 面鉴权未取证 | 5 条路由（`/health`、`/v1/agent/chat`、`/v1/agent/chat/stream`、`/v1/ops/observability/inspect`、`/v1/ops/observability/report`）未取证到鉴权/限流依赖（`api/middlewares.py` 未逐一取证） | `api/server.py`、`api/ops_router.py`、`api/middlewares.py` | 部署在非受信网络等同于开放 Agent 调用入口（未发现出处，confidence: low） |
| 幂等：请求面无幂等键 | `ChatTurnRequest` 未取证到幂等键 / 请求去重字段，`user_message` 重复提交会重复执行并重复写检查点 | `schemas/api.py:ChatTurnRequest` | 重试同一请求 → 重复 LLM 计费与重复落盘 |
| 幂等：断点恢复不得清库 | 复用同一 `session_id`（= `thread_id`）重启即可，检查点会自动跳过已完成 `step_id` | `config/persistence_budget.py`、知识卡 info_reflect_kbgen_playbook_v1 | 清库重跑 → 丢弃已完成步骤记录，白白重跑（实测需重跑 12 个已完成步骤） |
| 回滚：盐轮换不可逆 | 更换 `L3MemoryConfig.salt` 即切换目录命名空间 | `config/persistence_budget.py` | 既有用户级记忆全部不可见 = 清空长期画像，且无法回滚 |
| 回滚：种子覆盖无备份 | `policy_compiler --output` 直接覆盖种子 JSON，未见备份或 `--dry-run` | `infra/budget/policy_compiler.py:main()` | 误跑即丢失当前 `config/budget_policy.json`，只能靠 git 回滚 |
| 超时止损 | 会话总时长硬上限 12000s；git 本地 30s、远程 120s；服务请求 `request_timeout_seconds=60.0`；LLM `timeout_seconds=15.0`、`max_retries=2` | `docs/reports/长程任务分析报告1.md`、`infra/tools/git_tools.py`、`config/system_config.py` | 触及硬上限即被强制终止（实测前序浪费 128.9 分钟后被截断） |
| 输出截断 | log 默认 20 行（上限 100）、show 默认 4000 字符（上限 20000）、diff 上限 12000 字符 | `infra/tools/git_tools.py` | 调大截断阈值 → 大 diff/长日志撑爆上下文与预算 |
| 日志观测口径 | 观测层在 `infra/observability/core.py`；日志分析按 logger 主体分层统计（`telemetry` / `httpx` / `skills`），其中 `httpx` 记录数可作为 **LLM 调用次数** 的独立口径（案例：单任务 1060 次往返） | `infra/observability/core.py`、`docs/spec/Large_Log_Analysis_Spec.md` | 混用主体统计会把外部 HTTP 与 LLM 调用混淆，误判预算消耗 |
| 人读提示横幅 | 接力/熔断日志使用人类可读横幅 `【单步滚动接力通知 (第 k/N 棒)】`；预算卡草案日志样例 `max_step_relays: {n}` | `docs/reports/长程任务分析报告1.md`、`components/reflection/budget_miner.py` | 日志格式变更会使按横幅解析的运维脚本失效（未取证到解析方，低置信度） |
| 运维 HTTP 面 | `/v1/ops/observability/inspect`、`/v1/ops/observability/report` 供运维观测与报告导出（响应字段未取证） | `api/ops_router.py:ops_router` | 报告类接口可能生成大体积响应，需沿用截断类约束（低置信度） |

## 相关页面

- 配置与开关 → [[repos/Langgraph/specifications]]
- 接口签名与路由 → [[repos/Langgraph/api-surface]]
- 依赖与外部凭据 → [[repos/Langgraph/api-depend]]
- 安全与超时类硬约束 → [[repos/Langgraph/constraints]]
- 场景 → [[repos/Langgraph/usecases/单轮问答请求处理]]、[[repos/Langgraph/usecases/流式问答请求处理]]、[[repos/Langgraph/usecases/长程任务执行与滚动接力]]
