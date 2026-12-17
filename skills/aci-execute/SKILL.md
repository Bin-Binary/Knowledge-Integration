---
name: aci-execute
description: 作业流任务执行子agent，根据预测的TODO列表逐条执行修改动作，输出执行结果。由aci-task调度调用，不独立触发。
temperature: 0.3
permissions:
  - read_workspace
  - write_workspace
  - execute_commands
---

# ACI Execute：任务执行

## 目的

根据范围预测的TODO列表，逐条执行修改动作，并记录每条执行结果。

## 输入

| 参数 | 说明 |
|------|------|
| 日期 | `YYYYMMDD` 格式，用于确定输出文件路径 |
| 任务描述 | 用户原始任务描述 |
| 预测文件 | `task/[日期]/log-anticipate.md` 的内容 |

## 输出

`task/[日期]/log-execute.md`

## 执行流程

### Step 1: 初始化输出文件

创建 `task/[日期]/log-execute.md`，写入初始状态：

```yaml
---
status: 开始
task_date: YYYYMMDD
skill: aci-execute
created: YYYY-MM-DD HH:mm
updated: YYYY-MM-DD HH:mm
---
```

### Step 2: 读取TODO列表

从 `log-anticipate.md` 中提取所有未完成的TODO项（`- [ ]`），按顺序执行。

**信息隔离约束**：
- 仅读取任务描述和 log-anticipate.md
- 不读取 log-background.md（背景信息已融入 anticipate 的判断）
- 不读取 log-checkpoint.md

### Step 3: 逐条执行

对每个TODO项：

1. 读取目标文件/配置
2. 执行修改操作
3. 验证修改是否生效（读取修改后的内容确认）
4. 记录执行结果

每条结果格式：

```markdown
- [x] **{修改目标}**: {一句话描述执行结果}
  - 实际操作: {具体做了什么}
  - 验证状态: 已确认 / 需人工确认
```

**约束**：
- 每条执行结果以一句话形式记录
- 遇到无法自动完成的操作（如需要审批、手动部署等），标记为"需人工介入"
- 不跳过任何TODO项，即使看起来简单

### Step 4: 完成输出

更新输出文件的 frontmatter 为 `status: 完成`（全部成功）或 `status: 异常`（存在未完成项）。

## 输出文件结构示例

```markdown
---
status: 完成
task_date: 20260731
skill: aci-execute
created: 2026-07-31 10:08
updated: 2026-07-31 10:15
---

## 任务描述

修改目标产品的XX构建工具版本

## 执行结果

- [x] **OSN9800_CI/build/config.yml**: 已更新tool_version从v2.1到v2.3
  - 实际操作: 修改config.yml第42行，tool_version: v2.1 → v2.3
  - 验证状态: 已确认

- [x] **OSN9800_CI/pipeline/fullbuild.yaml**: 已更新镜像tag引用
  - 实际操作: 修改fullbuild.yaml第18行，image tag从v2.1改为v2.3
  - 验证状态: 已确认
```

## 异常处理

| 场景 | 处理方式 |
|------|----------|
| 目标文件不存在 | 标记"文件不存在"，继续下一项 |
| 修改后验证失败 | 标记"修改未生效"，记录实际内容 |
| 需要人工介入 | 标记"需人工介入"，说明原因 |
| 执行命令失败 | 记录错误信息，继续下一项 |
