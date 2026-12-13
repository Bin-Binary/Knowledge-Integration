---
title: 本地沙箱与权限守卫 · 设计约束
type: submodule
created: 2026-06-10
updated: 2026-06-10
repo: infra
sources:
  - sources/infra/backends/sandbox.py
  - sources/infra/backends/permissions.py:WorkspacePathGuard
  - sources/infra/backends/factory.py:BackendFactory.create()
confidence: medium
status: active
---

# 设计约束：本地沙箱与权限守卫

## 硬约束

1. **边界校验不可跳过**：任何进后端执行的路径/工作目录必须经 `WorkspacePathGuard`；拒绝即返回错误文本，不得降级放行。
2. **stdin 必须关闭**：命令执行以 `stdin=DEVNULL` 运行，禁止交互式阻塞。
3. **超时必熔断**：命令必须有超时上限，超时即终止进程并回灌错误，禁止无界等待。
4. **输出必须截断**：超长输出裁剪并标注，避免模型上下文被灌爆。
5. **代码页显式**：Windows 下先 `chcp 65001` 再执行，保证 UTF-8 输出可解码。
6. **错误不抛穿**：执行失败以结构化文本回灌模型；仅后端不可恢复异常上抛至运行器归一。

## 设计原则

- **最小可执行面**：只暴露受控 shell 与受控文件读写，不暴露任意系统 API。
- **跨平台等价**：bash 定位与代码页处理封装在沙箱内，上层命令语义一致。
- **反退化**：对"看似成功但输出不可用"的形态（乱码、空输出、被截断关键行）保持警戒（低置信度：具体判据待核）。

## 错误处理

| 失败类型 | 处理 | 上抛 |
|---|---|---|
| 路径越界 | 守卫拒绝 + 错误文本 | 否 |
| bash 缺失 | 定位失败 + 明确错误文本 | 否 |
| 命令超时 | 熔断终止 + 超时错误 | 否 |
| 后端内部异常 | 统一异常映射 | 是 |

## 隐式约定

- 三模式的选择在装配期确定，运行期不切换；切换模式需重建 worker。
- 沙箱与文件后端共享同一工作区根与守卫实例，二者定义漂移会造成"能写不能读"类不一致。
