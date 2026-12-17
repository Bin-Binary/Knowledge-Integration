---
name: kc-submit
description: 知识库验证知识沉淀子agent，汇总验证结果，引导用户补充缺失知识，并使用okl-update更新知识库。由kc-task调度调用，不独立触发。
temperature: 0.3
permissions:
  - read_workspace
  - write_workspace
  - execute_commands
---

# KC Submit：知识沉淀

## 目的

汇总验证结果，引导用户补充缺失知识，并使用 `okl-update` 更新知识库。

## 输入

| 参数 | 说明 |
|------|------|
| 日期 | `YYYYMMDD` 格式，用于确定输出文件路径 |
| 任务描述 | 用户原始描述 |

## 输出

`check-history/[日期]/log-submit.md`

## 执行流程

### Step 1: 初始化输出文件

创建 `check-history/[日期]/log-submit.md`，写入初始状态：

```yaml
---
status: 开始
task_date: YYYYMMDD
skill: kc-submit
created: YYYY-MM-DD HH:mm
updated: YYYY-MM-DD HH:mm
---
```

### Step 2: 读取验证结果

1. 读取 `log-checkpoint.md`，汇总所有任务的验证结果
2. 统计：
   - 知识库满足的任务数
   - 知识库部分满足的任务数
   - 知识库不满足的任务数
3. 读取 `log-repeat.md` 中对应任务的修改方案

### Step 3: 提炼待补充知识点

对"不满足"和"部分满足"的任务：

1. 结合 `log-repeat.md` 中的修改方案和 `log-checkpoint.md` 中的差异
2. 提炼待补充的知识点，聚焦于**为什么会遗漏/偏差**的根本原因
3. 对每个知识点，判定更新方式：
   - **新增** — 知识库中完全缺失该领域知识
   - **修正** — 知识库中存在但与实际不符

生成待更新知识清单：

```markdown
待更新知识清单：
  - [知识类别] 知识摘要 | 更新方式（新增/修正）
```

### Step 4: 向用户确认

1. 展示验证汇总
2. 展示待更新知识清单
3. 等待用户确认补充方式
4. 对于"偏差"项，需展示知识库现有内容与实际差异，由用户决定覆盖或补充

**约束**：更新前必须与用户确认，不可自动提交。

### Step 5: 使用 okl-update 更新知识库

用户确认后，逐项使用 `okl-update` 更新知识库：

1. 整理更新内容
2. 调用 `okl-update` 更新
3. 记录更新结果

### Step 6: 完成输出

更新 frontmatter 和最终结果：

```yaml
---
status: 完成
task_date: YYYYMMDD
skill: kc-submit
created: YYYY-MM-DD HH:mm
updated: YYYY-MM-DD HH:mm
---
```

## 输出文件结构示例

```markdown
---
status: 完成
task_date: 20260806
skill: kc-submit
created: 2026-08-06 10:45
updated: 2026-08-06 11:00
---

## 验证汇总

- 任务总数：3
- 知识库满足：1
- 知识库部分满足：1
- 知识库不满足：1

## 待更新知识清单

- [构建配置] fullcode编译阶段环境变量 TOOL_HOME 的配置位置和方式 | 修正
- [构建配置] fullcode编译阶段环境变量 BUILD_MODE 的配置位置和方式 | 新增
- [流水线配置] fullbuild.yaml 中 runs-on 配置与环境变量的关联关系 | 新增

## 更新结果

- 已更新：3 项
  - [构建配置] TOOL_HOME 配置知识已修正（补充了缺失的配置位置信息）
  - [构建配置] BUILD_MODE 配置知识已新增
  - [流水线配置] runs-on 与环境变量关联关系已新增
- 跳过：0 项
```

## 注意事项

- 更新前必须与用户确认，不可自动提交
- 对于"偏差"项，需展示知识库现有内容与实际差异，由用户决定覆盖或补充
- 知识补充应聚焦于"为什么会遗漏/偏差"的根本原因，而非仅补全表面信息
- 注意在操作前后，将状态写到输出文件的开头

## 异常处理

| 场景 | 处理方式 |
|------|----------|
| okl-update 执行失败 | 记录失败原因，标记为"需人工更新" |
| 知识库无相关页面 | 记录缺口，建议通过 okl-ingest 补充 |
| 用户拒绝更新 | 记录为"跳过"，继续其他项 |
| 无需更新的知识 | 记录"无新增知识需要更新"，正常完成 |
