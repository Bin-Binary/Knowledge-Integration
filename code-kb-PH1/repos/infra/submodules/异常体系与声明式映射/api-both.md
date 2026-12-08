---
title: 异常体系与声明式映射 · 对外与对内接口
type: submodule
created: 2026-12-08
updated: 2026-12-08
repo: infra
sources:
  - sources/infra/registry_exception_mapper.py
  - sources/infra/exceptions.py:AgentBusinessError
confidence: medium
status: active
---

# 对外与对内接口

结论先行：对外只有**两个入口**——"抛一个带分类的异常"和"映射一个任意异常"；对内是规则注册与匹配。任何上层代码都不该自己拼 error_code 字符串。

## 对外接口

| 接口 | 形态 | 用途 |
|---|---|---|
| `AgentBusinessError` | 业务异常基类，携带分类信息 | 主动失败时抛出；上层可 `except` 它做统一处理 |
| 映射入口（`registry_exception_mapper`） | 输入任意异常 → 输出规格化结果（分类 + 消息，必要时含建议动作） | 边界处统一转换：工具出口、runner 出口、API 出口 |
| 默认规则表（`default_exception_specs`） | 内置规格集合 | 开箱即用，无需注册 |

## 对内接口

| 接口 | 作用 | 契约 |
|---|---|---|
| 规则注册 | 把"匹配条件 + 规格"加入映射器 | 后注册的更具体规则优先；重复注册需明确覆盖策略 |
| 匹配条件 | 按异常类型 / 消息特征 / 上下文匹配 | 避免过宽的消息关键字匹配，易误吞 |
| 规格结构 | 描述 error_code、消息模板、可恢复性、建议动作 | 字段稳定即契约稳定 |

## 契约要点

1. **error_code 命名空间化**：采用 `域.子域.原因` 形式（如 `integration.path_access_denied`），域段稳定，原因段可扩展。
2. **消息模板不含敏感信息**：不得内联绝对路径、token、堆栈；路径需先经虚拟化。
3. **可恢复性显式标注**：规格需说明该错误是否值得重试，供上层与容灾层决策。
4. **同步接口**：映射是纯计算，不 I/O、不阻塞，可在异常处理路径中安全调用。
5. **不抛二次异常**：映射过程自身必须失败安全（匹配不到就落到兜底规格），否则会掩盖原始错误。

## 使用范式

```python
try:
    do_something()
except Exception as exc:            # 边界处统一收口
    spec = map_exception(exc)       # 任意异常 -> 规格
    return spec.as_tool_result()    # 给模型看的是文本，不是堆栈
```

## 相关页面

- 规则匹配优先级与状态：[[repos/infra/submodules/异常体系与声明式映射/state-transition]]
- 规格字段：[[repos/infra/submodules/异常体系与声明式映射/data-models]]
