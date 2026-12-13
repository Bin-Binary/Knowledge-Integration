---
title: 模型适配器
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/adapters.py
  - sources/infra/exceptions.py
  - sources/infra/__init__.py
confidence: medium
status: active
---

# 约束：模型适配器
> 本单元的硬约束集中在「构造期不发起网络副作用」「凭据只从声明/环境读取」「失败统一上抛为仓内异常体系」。

## 输入约束
- 模型声明必须包含可判定的 provider 标识与 model 名；缺项属配置错误，应在构造期快速失败而非留到调用期。
- 凭据不得硬编码在调用方，须经声明或环境注入；本单元不落盘、不打印凭据。
- 上层传入的参数（温度、超时、最大 token 等）保持 provider 无关命名，provider 专属参数只允许在 `llm/` 侧出现。

## 运行时约束
- 构造入口按工厂语义实现：一次调用产出一个新实例，不在模块级缓存实例（缓存责任归上层运行时工厂）。
- 实例的线程安全由 provider SDK 决定，本单元不做并发保护；多线程共享同一实例的约束见 [[repos/infra/submodules/模型适配器/api-both]]。
- 未配置备用模型时，本单元不得擅自降级到其它 provider（降级决策属 [[repos/infra/submodules/模型灾备切换中间件/overview]]）。

## 失败与降级
- 构造失败统一抛出声明的仓内异常类型，由仓库级异常映射层转换为对外可读错误（见 `exceptions.py`、`registry_exception_mapper.py`）。
- 本单元**不做**重试、不做主备切换、不做伪终止续推。
- 若 provider SDK 在构造期即发起探测请求，其超时需受声明中的超时预算约束，不得无限阻塞装配流程。

## 禁止项
- 禁止在上层直接 import provider SDK（绕过本单元）。
- 禁止在本单元内写入任何业务状态或全局单例。
- 禁止把 provider 专属参数名泄漏到 `DeepWorkerSpec` 的公共字段。
