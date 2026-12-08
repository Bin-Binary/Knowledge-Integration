---
title: 受控文件后端与路径安全 · 特性耦合
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/backends/factory.py:BackendFactory.create
  - sources/infra/backends/permissions.py:WIKI_THREE_STAGE_RULES
  - sources/infra/backends/sandbox.py:is_degenerate_file_write_command
confidence: medium
status: active
---

# 特性耦合

结论先行：本子模块与「profile 选择」「工具暴露范围」「异常映射」三处强耦合；改 profile 会同时改变可用工具集与错误码分布，是本文档最需要预警的耦合面。

## 耦合矩阵

| 耦合对象 | 耦合方式 | 方向 | 变更风险 |
|---|---|---|---|
| `BackendProfile` 三档 | 档位决定守卫规则、shell 是否可用、默认根目录 | 配置 → 行为 | 高：加档位会波及工厂、守卫规则表、上层装配 |
| 文件类工具集 | 工具直接持有 backend 实例，能力上限即后端能力 | 后端 → 工具 | 中：后端收紧会导致既有工具静默失败 |
| 异常映射表 | 拒绝原因需有对应 `error_code`，否则退化为通用错误 | 后端 → 异常 | 中：新增拒绝原因要同步补 spec |
| `deepagents` `BackendProtocol` | 方法签名受上游协议约束 | 上游 → 本模块 | 高：上游升级即需同步同步/异步两套方法 |

## 关键耦合细节

1. **profile 与 shell 是两件事但常被混用**：`local_sandbox` 才允许 `enable_shell`，其余档位即使传了 `enable_shell` 也不应生效。耦合点在工厂装配阶段一次性决定。
2. **`wiki_restricted` 的三阶段规则**（`WIKI_THREE_STAGE_RULES`）按操作类型分级：读放行面大、写放行面小、删/改需显式命中规则。它把"知识库只能追加"这一业务约束编码进安全层，属于**安全层反向依赖业务约定**的典型耦合，改动需与知识库维护方确认。
3. **退化命令检测**：`is_degenerate_file_write_command` 拦的是"用 shell 绕过文件守卫写文件"这一类逃逸，它是文件守卫与沙箱守卫之间的桥——删掉它就等于打开 shell 侧的后门。
4. **编码降级与工具输出格式耦合**：`fallback_read_utf8` 返回的是带提示的文本，工具上层若对内容做结构化解析（如读 JSON），需容忍该提示前缀。

## 反向依赖（本模块依赖别人）

- 依赖 [[repos/infra/submodules/异常体系与声明式映射/overview]] 的错误码命名体系来做可诊断输出。
- 依赖 [[repos/infra/submodules/DeepAgent运行时装配/overview]] 在装配期传入正确的 `workspace_root`，否则守卫的根不成立。
