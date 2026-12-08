---
title: 横切中间件链 · 约束
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/deepagent/middlewares/registry.py
  - sources/infra/deepagent/middlewares/context_window.py:compact_tool_messages
  - sources/infra/deepagent/middlewares/telemetry.py
confidence: medium
status: active
---

# 约束

结论先行：中间件必须满足"**可缺省、可重复、不改语义、不吞致命错**"四条。任何一条被破坏，都会表现为"偶发的、无法复现的"行为差异。

## 强约束

1. **顺序由注册表决定**：禁止在中间件内部再次调用别的中间件，禁止依赖 import 顺序。
2. **幂等**：同一请求重复经过某中间件，结果不变（尤其是 `normalize_to_virtual_path` 与 `compact_tool_messages`）。
3. **不改语义只改表示**：不得替模型做决策，不得修改工具返回的业务字段值。
4. **可缺省**：未启用某中间件时链路仍完整可跑；不得让其他中间件依赖它存在。
5. **容错分级**：
   - 守卫/准入类：失败必须阻断（fail-closed）。
   - 遥测/统计类：失败必须吞掉并降级（fail-open），不得因埋点失败中断 agent。

## 资源约束

| 约束 | 说明 |
|---|---|
| 窗口阈值 | 与目标模型上下文窗口挂钩，换模型需重估；阈值过低会丢掉必要上下文 |
| 工具消息残留 | 压缩后保留占位提示，占位文本本身也有 token 成本，不宜过多 |
| 遥测体量 | 每轮上报字段需克制，避免日志成本超过业务成本 |

## 能力边界

- 不做真正的语义摘要（不调用模型做 LLM-summary），压缩是结构化的截断与占位，因此可能损失细节。
- 不做跨轮记忆，不在中间件里存会话状态。
- 不负责鉴权：身份与凭据由上层提供，中间件只做准入裁决。
- 不负责重试：模型侧重试由 [[repos/infra/submodules/LLM容灾适配/overview]] 负责，中间件不要叠加重试。

## 维护提示

- `infra/middlewares/` 下的门面文件一旦加入逻辑，就会出现两处实现，属明确禁止。
- 新增中间件必须同步 [[repos/infra/api-surface]] 与本文档顺序说明。
