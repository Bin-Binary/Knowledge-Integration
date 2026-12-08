---
title: infra 全局约束清单
type: constraints
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/backends/permissions.py:DEFAULT_DENIED_PATTERNS
  - sources/infra/backends/sandbox.py:MAX_SHELL_OUTPUT_CHARS
  - sources/infra/deepagent/spec.py:DeepWorkerSpec
confidence: high
status: active
---

# 全局约束清单

结论先行：本页是跨子模块的**总约束账本**。任何变更若触碰下列任一条，都需要显式评审，而不是"顺手改掉"。

## 一、安全不变量

| 约束 | 说明 | 破防后果 |
|---|---|---|
| 所有文件操作经守卫 | 不允许旁路 `WorkspacePathGuard` | 目录逃逸 |
| 黑名单优先 | `.env`、`*.pem`、`*.key`、`*.p12`、`*.pfx`、`.git/*` 一律拒绝 | 凭据泄漏 |
| 默认拒绝 | 未命中规则即拒绝 | 权限泛化 |
| shell 需显式开启 | 仅 `local_sandbox` 档 | 任意命令执行 |
| 退化命令检测 | 禁止用 shell 绕过文件守卫写文件 | 后门 |
| 拒绝返回文本不抛异常 | 让模型可自我纠正 | agent 循环崩溃 |
| 一切面向模型的文本脱敏 | 无绝对路径、凭据、堆栈 | 信息泄漏 |

## 二、行为不变量

| 约束 | 说明 |
|---|---|
| `DeepWorkerSpec` 不可变 | 装配后不可改；不同行为造新 spec |
| 装配无半成品 | 任一步失败即抛异常 |
| 中间件顺序由注册表决定 | 不依赖 import 顺序 |
| 子智能体只读白名单 | `SUBAGENT_INHERITED_READONLY_TOOLS` 之外不继承 |
| 工具名即契约 | 改名需别名过渡 |
| error_code 只增不改 | 语义变化用新码 |
| 观测失败静默 | 不得影响主流程 |
| 观测上下文成对绑定/复位 | 防日志串味 |

## 三、资源上限

| 约束 | 默认值 | 位置 |
|---|---|---|
| shell 输出 | 24000 字符 | `backends/sandbox.py` |
| shell 超时 | 60 秒 | `backends/sandbox.py` |
| grep 降级匹配 | 500 条 | `backends/encoding_fallback.py` |
| 子智能体轮次 | 8 / 55（分级） | `deepagent/subagents.py` |
| 模型重试 attempt | 有上限 | `llm/resilient_model.py` |

## 四、平台与兼容约束

- Windows：路径大小写不敏感、长路径前缀需剥离；外部命令统一 UTF-8 容错解码。
- Python：依赖 pydantic v2 语义；`PYTHONUTF8=1` 由包入口设置。
- 第三方大版本升级（LangChain / `deepagents`）需回归四条模型路径（sync/async/batch/stream）与中间件链。

## 五、明确不做的事

- 不做分布式调度、不做跨进程图共享、不做 checkpoint（属上层）。
- 不做业务权限（无身份概念），只做路径与操作级裁决。
- 不做 prompt 内容治理与业务语义校验。
- 不做真正的语义摘要压缩（仅结构化截断 + 占位）。

## 相关页面

- 各子模块约束：[[repos/infra/submodules/受控文件后端与路径安全/constrains]]、[[repos/infra/submodules/横切中间件链/constrains]]、[[repos/infra/submodules/LLM容灾适配/constrains]]、[[repos/infra/submodules/工具技能与MCP扩展/constrains]]
- 规范条款：[[repos/infra/specifications]]
