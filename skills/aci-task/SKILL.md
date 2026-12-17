---
name: aci-task
description: 作业流主流程调度器，约束用户任务按照"背景探索→范围预测→执行→校验→沉淀"的固定PDCA流程执行。当用户提出具体工程任务（修改配置、更新工具版本、调整流水线等）时触发此skill。触发词："执行任务"、"帮我做"、"修改XX"、"更新XX"
temperature: 0.3
permissions:
  - read_workspace
  - write_workspace
  - execute_commands
---

# ACI Task：作业流主流程调度器

## 目标

约束用户的工程任务按照固定流程执行，确保每个任务都经过"背景探索→范围预测→执行→校验→知识沉淀"的完整闭环，避免遗漏和盲目操作。

## 整体流程

```
用户任务
  │
  ▼
┌──────────────┐
│ aci-background│ ← 探索任务背景
└──────┬───────┘
       ▼
┌──────────────┐
│ aci-anticipate│ ← 预测修改范围
└──────┬───────┘
       ▼
┌──────────────┐
│ aci-execute   │ ← 执行任务动作
└──────┬───────┘
       ▼
┌──────────────┐
│ aci-checkpoint│ ← 校验异常项 ──┐
└──────┬───────┘                │
       │ 通过                    │ 未通过（PDCA循环）
       ▼                        │
┌──────────────┐                │
│ aci-submit    │ ← 知识沉淀     │
└──────────────┘                │
                                │
       ┌────────────────────────┘
       ▼
  重新调用 aci-anticipate
  （传入 aci-execute 输出）
       │
       ▼
  重新调用 aci-execute
       │
       ▼
  重新调用 aci-checkpoint
  （循环直至通过）
```

## 任务目录规范

每个用户任务在 `task/` 下生成对应目录：

```
task/
└── [YYYYMMDD]/              ← 日期目录
    ├── log-background.md     ← 背景探索输出
    ├── log-anticipate.md     ← 范围预测输出
    ├── log-execute.md        ← 执行结果输出
    ├── log-checkpoint.md     ← 校验结果输出
    └── log-submit.md         ← 沉淀结果输出
```

同一日内多个任务共享目录；如需区分，可在日期后加序号：`task/20260731-2/`

## 日志文件格式

每个日志文件必须以 YAML frontmatter 开头，记录状态：

```yaml
---
status: 开始 | 完成 | 知识缺失 | 异常
task_date: YYYYMMDD
skill: aci-xxx
created: YYYY-MM-DD HH:mm
updated: YYYY-MM-DD HH:mm
---
```

## 执行步骤

### Step 1: 初始化任务目录

1. 根据当前日期，确认任务目录 `task/[YYYYMMDD]/`
2. 如果目录不存在则创建
3. 向用户确认任务描述

### Step 2: 调用 aci-background

通过 Skill 工具调用 `/aci-background`，传入：
- **日期**：`YYYYMMDD`
- **任务描述**：用户原始描述

等待执行完成，读取 `task/[YYYYMMDD]/log-background.md` 确认 status：
- **status 为"完成"** → 进入 Step 3
- **status 为"知识缺失"** → 向用户展示知识缺失清单，提示补充知识，**中止任务**
  - 用户补充知识后（通过 okl-ingest / okl-update 或手动提供），可重新触发 `/aci-background`

### Step 3: 调用 aci-anticipate

通过 Skill 工具调用 `/aci-anticipate`，传入：
- **日期**：`YYYYMMDD`
- **任务描述**：用户原始描述
- **背景文件**：`task/[YYYYMMDD]/log-background.md`

等待执行完成，读取 `task/[YYYYMMDD]/log-anticipate.md` 确认 status 为"完成"。

### Step 4: 调用 aci-execute

通过 Skill 工具调用 `/aci-execute`，传入：
- **日期**：`YYYYMMDD`
- **任务描述**：用户原始描述
- **预测文件**：`task/[YYYYMMDD]/log-anticipate.md`

等待执行完成，读取 `task/[YYYYMMDD]/log-execute.md` 确认 status 为"完成"。

### Step 5: 调用 aci-checkpoint

通过 Skill 工具调用 `/aci-checkpoint`，传入：
- **日期**：`YYYYMMDD`
- **预测文件**：`task/[YYYYMMDD]/log-anticipate.md`
- **执行文件**：`task/[YYYYMMDD]/log-execute.md`

读取 `task/[YYYYMMDD]/log-checkpoint.md`：
- 如果校验通过 → 进入 Step 6
- 如果校验未通过 → 进入 PDCA 循环

### Step 6（PDCA 循环）

当 checkpoint 校验未通过时：

1. 重新调用 `/aci-anticipate`，额外传入 `task/[YYYYMMDD]/log-execute.md` 的内容作为反馈
2. 重新调用 `/aci-execute`，使用更新后的 anticipate 输出
3. 重新调用 `/aci-checkpoint`
4. 如果仍未通过，继续循环，但**最多3轮**
5. 3轮后仍未通过，向用户报告异常，等待用户决策

### Step 7: 调用 aci-submit

校验通过后，通过 Skill 工具调用 `/aci-submit`，传入：
- **任务描述**：用户原始描述
- **预测文件**：`task/[YYYYMMDD]/log-anticipate.md`

等待执行完成，向用户汇报任务完成状态。

## 信息隔离原则

**关键约束**：aci-anticipate、aci-execute、aci-checkpoint 三个阶段之间必须保持信息隔离：

- 每个子skill只读取指定的输入文件，不继承主流程的完整上下文
- anticipate 只看 background 输出，不看 execute 的结果
- execute 只看 anticipate 输出，不看 checkpoint 的判断
- checkpoint 只看 anticipate 和 execute 输出，不做额外推断

**目的**：防止后续阶段的信息"污染"前期阶段的独立判断，确保 checkpoint 能客观校验。

## 异常处理

| 场景 | 处理方式 |
|------|----------|
| background 输出状态为"知识缺失" | 向用户展示缺失清单，提示补充知识，中止任务 |
| background 输出状态为"异常" | 向用户报告，确认是否继续 |
| anticipate 输出状态为"异常" | 向用户报告，确认是否继续 |
| execute 输出状态为"异常" | 进入 PDCA 循环 |
| checkpoint 3轮仍未通过 | 向用户报告，等待决策 |
| 任务目录已存在 | 追加到现有目录，不覆盖已有文件 |

## 汇报格式

任务完成后，向用户输出汇总：

```markdown
## 任务完成报告

- **任务描述**: {用户原始描述}
- **任务目录**: task/{YYYYMMDD}/
- **执行轮次**: {PDCA循环次数}
- **最终状态**: 通过 / 异常

### 各阶段状态
| 阶段 | 状态 | 日志文件 |
|------|------|----------|
| 背景探索 | 完成 | log-background.md |
| 范围预测 | 完成 | log-anticipate.md |
| 任务执行 | 完成 | log-execute.md |
| 校验检查 | 完成 | log-checkpoint.md |
| 知识沉淀 | 完成 | log-submit.md |
```
