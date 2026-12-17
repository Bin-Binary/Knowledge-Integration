---
name: kc-task
description: 知识库验证主流程调度器，约束验证任务按照"切片采集→重复验证→校验对比→知识沉淀"的固定流程执行。当用户要求验证知识库、用代码仓历史验证知识时触发。触发词："验证知识库"、"kc验证"、"基于代码仓验证知识"
temperature: 0.3
permissions:
  - read_workspace
  - write_workspace
  - execute_commands
---

# KC Task：知识库验证主流程调度器

## 目标

约束知识库验证任务按照固定流程执行，用代码仓的历史提交信息验证知识库的指导能力，确保每个验证任务都经过"切片采集→重复验证→校验对比→知识沉淀"的完整闭环。

## 整体流程

```
用户验证任务（目标代码仓 + 日期范围）
  │
  ▼
┌──────────────┐
│ kc-section   │ ← 采集目标日期内的代码提交，按标准格式输出切片
└──────┬───────┘
       ▼
┌──────────────┐
│ kc-repeat    │ ← 基于知识库推导修改方案（信息隔离，并行<=5）
└──────┬───────┘
       ▼
┌──────────────┐
│ kc-checkpoint│ ← 对比推导方案与原始提交的差异
└──────┬───────┘
       │
       ▼
┌──────────────┐
│ kc-submit    │ ← 汇总验证结果，补充缺失知识
└──────────────┘
```

## 目录规范

```
check-history/
├── [目标代码仓名]/          # 目标代码仓某几次提交的切片信息
│   ├── [hash1].md           # 单个提交的完整切片
│   └── [hash2].md
└── [YYYYMMDD]/              # 某次验证的执行记录
    ├── log-section.md
    ├── log-repeat.md
    ├── log-checkpoint.md
    └── log-submit.md
```

- 切片数据（`check-history/[代码仓名]/[hash].md`）可跨日期复用
- 执行记录（`check-history/[日期]/log-*.md`）按日期独立

## 日志文件格式

每个日志文件必须以 YAML frontmatter 开头，记录状态：

```yaml
---
status: 开始 | 完成 | 异常
task_date: YYYYMMDD
skill: kc-xxx
created: YYYY-MM-DD HH:mm
updated: YYYY-MM-DD HH:mm
---
```

## 执行步骤

### Step 1: 初始化任务目录

1. 根据当前日期，确认任务目录 `check-history/[YYYYMMDD]/`
2. 如果目录不存在则创建
3. 向用户确认：目标代码仓路径、目标分支、日期范围

### Step 2: 调用 kc-section

通过 Skill 工具调用 `/kc-section`，传入：
- **日期**：`YYYYMMDD`
- **目标代码仓路径**
- **起始日期**
- **结束日期**

等待执行完成，读取 `check-history/[YYYYMMDD]/log-section.md` 确认 status 为"完成"。

### Step 3: 并行调用 kc-repeat

逐条读取 `log-section.md` 中的修改意图（任务），每条任务对应一个 `kc-repeat` 子流程：

1. 从 `log-section.md` 中提取所有 `commit_hash | 变更意图摘要` 行
2. 对每个变更意图，通过 Skill 工具调用 `/kc-repeat`，传入：
   - **日期**：`YYYYMMDD`
   - **目标代码仓路径**
   - **目标节点hash**（来自 commit_hash）
   - **任务描述**：变更意图摘要
3. **并行约束**：同时执行的 kc-repeat 子任务 <= 5 个
4. **信息隔离**：kc-repeat 通过子 agent 调用，禁止访问 `check-history/[代码仓名]/[hash].md` 和前面流程获取的信息

### Step 4: 调用 kc-checkpoint

所有 kc-repeat 执行完成后，通过 Skill 工具调用 `/kc-checkpoint`，传入：
- **日期**：`YYYYMMDD`
- **目标代码仓名**

读取 `check-history/[YYYYMMDD]/log-checkpoint.md`：
- 记录验证结果供 kc-submit 使用

### Step 5: 调用 kc-submit

通过 Skill 工具调用 `/kc-submit`，传入：
- **日期**：`YYYYMMDD`
- **任务描述**：用户原始描述

等待执行完成，向用户汇报验证完成状态。

## 信息隔离原则

**关键约束**：kc-repeat 必须保持信息隔离：

- kc-repeat 只能通过 `okl-query` 读取知识库、加载 AGENTS.md、探索目标仓
- kc-repeat **禁止**访问 `check-history/[代码仓名]/[hash].md`（原始切片）
- kc-repeat **禁止**访问前面流程获取的信息
- kc-checkpoint 是**唯一**允许突破隔离读取原始切片的环节

**目的**：确保 kc-repeat 的推导完全基于知识库，验证知识库的真实指导能力。

## 异常处理

| 场景 | 处理方式 |
|------|----------|
| kc-section 无有效提交 | 提示用户调整日期范围 |
| kc-repeat 执行失败 | 记录失败，继续其他任务，不影响整体流程 |
| kc-checkpoint 发现知识缺失 | 不中止流程，记录到 log-checkpoint.md，由 kc-submit 统一处理 |
| 切片数据已存在 | 直接复用，跳过采集 |

## 汇报格式

任务完成后，向用户输出汇总：

```markdown
## 知识库验证报告

- **验证目标**: {代码仓名}
- **日期范围**: {起始日期} ~ {结束日期}
- **任务目录**: check-history/{YYYYMMDD}/

### 验证汇总
| 指标 | 结果 |
|------|------|
| 切片任务总数 | X |
| 知识库满足 | Y |
| 知识库部分满足 | Z |
| 知识库不满足 | W |

### 各阶段状态
| 阶段 | 状态 | 日志文件 |
|------|------|----------|
| 切片采集 | 完成 | log-section.md |
| 重复验证 | 完成 | log-repeat.md |
| 校验对比 | 完成 | log-checkpoint.md |
| 知识沉淀 | 完成 | log-submit.md |
```
