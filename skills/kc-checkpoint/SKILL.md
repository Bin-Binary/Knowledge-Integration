---
name: kc-checkpoint
description: 知识库验证校验对比子agent，对比kc-repeat推导的修改方案与原始提交实际修改的差异，验证知识库的指导能力。由kc-task调度调用，不独立触发。
temperature: 0.3
permissions:
  - read_workspace
  - write_workspace
---

# KC Checkpoint：校验对比

## 目的

对比 `kc-repeat` 基于知识库推导的修改方案与原始提交实际修改的差异，验证知识库的指导能力。

## 输入

| 参数 | 说明 |
|------|------|
| 日期 | `YYYYMMDD` 格式，用于确定输出文件路径 |
| 目标代码仓名 | 用于定位原始切片目录 |

## 输出

`check-history/[日期]/log-checkpoint.md`

## 执行流程

### Step 1: 初始化输出文件

创建 `check-history/[日期]/log-checkpoint.md`，写入初始状态：

```yaml
---
status: 开始
task_date: YYYYMMDD
skill: kc-checkpoint
created: YYYY-MM-DD HH:mm
updated: YYYY-MM-DD HH:mm
---
```

### Step 2: 读取重复验证结果

逐条读取 `log-repeat.md` 中的修改方案，提取每个任务的：
- 变更意图
- 知识库信息是否满足
- 推导的修改内容（文件路径 + 修改内容）

### Step 3: 读取原始切片

根据 `log-section.md` 中的 commit_hash，读取 `check-history/[代码仓名]/[hash].md` 获取原始 diff。

**注意**：这是唯一允许突破隔离读取原始切片的环节。

### Step 4: 逐文件对比

对每个任务，逐文件对比 kc-repeat 推导的修改与原始 diff：

差异判定标准：
- **一致** — 修改路径和内容方向基本吻合
- **遗漏** — 原始修改中有文件未被 kc-repeat 覆盖
- **偏差** — 修改路径一致但内容方向不同

每条结果格式：

```markdown
### 任务：[变更意图（需求）]

对比结果：
  - 文件路径：路径1
    重复修改：[kc-repeat推导的内容摘要]
    原始修改：[原始diff中的内容摘要]
    差异判定：一致/遗漏/偏差
  - 文件路径：路径2
    ...

知识库覆盖判定：满足/部分满足/不满足
异常项汇总：遗漏 X 项，偏差 Y 项
```

### Step 5: 汇总判定

对每个任务的知识库覆盖判定：
- **满足** — 无遗漏、无偏差（全部一致）
- **部分满足** — 存在遗漏或偏差，但核心路径被覆盖
- **不满足** — 关键路径遗漏或偏差

### Step 6: 完成输出

更新 frontmatter：

```yaml
---
status: 完成
task_date: YYYYMMDD
skill: kc-checkpoint
created: YYYY-MM-DD HH:mm
updated: YYYY-MM-DD HH:mm
---
```

## 输出文件结构示例

```markdown
---
status: 完成
task_date: 20260806
skill: kc-checkpoint
created: 2026-08-06 10:30
updated: 2026-08-06 10:40
---

### 任务：更新构建工具版本从v2.1到v2.3

对比结果：
  - 文件路径：OSN9800_CI/build/config.yml
    重复修改：将 tool_version 字段从 v2.1 修改为 v2.3
    原始修改：tool_version: v2.1 → v2.3
    差异判定：一致
  - 文件路径：OSN9800_CI/pipeline/fullbuild.yaml
    重复修改：更新构建步骤中的工具镜像 tag 引用
    原始修改：image tag从v2.1改为v2.3，并新增了环境变量 TOOL_HOME
    差异判定：偏差（遗漏了环境变量 TOOL_HOME 的配置）

知识库覆盖判定：部分满足
异常项汇总：遗漏 0 项，偏差 1 项

### 任务：新增fullcode编译阶段的环境变量配置

对比结果：
  - 文件路径：OSN9800_CI/pipeline/fullbuild.yaml
    重复修改：新增 BUILD_TYPE 环境变量
    原始修改：新增 BUILD_TYPE 和 BUILD_MODE 两个环境变量，并修改了runs-on配置
    差异判定：偏差（遗漏了 BUILD_MODE 和 runs-on 配置）
  - 文件路径：OSN9800_CI/.codehub/envs/build.env
    重复修改：未知（知识库无匹配）
    原始修改：新增 BUILD_MODE=default
    差异判定：遗漏

知识库覆盖判定：不满足
异常项汇总：遗漏 1 项，偏差 1 项
```

## 注意事项

- 对比重点不是逐行 diff 精确匹配，而是**修改意图和影响范围**是否一致
- 如果存在异常项，知识库覆盖判定为"部分满足"或"不满足"
- 注意在操作前后，将状态写到输出文件的开头

## 异常处理

| 场景 | 处理方式 |
|------|----------|
| 原始切片文件不存在 | 标记"切片数据缺失"，无法对比，判定为不满足 |
| kc-repeat 未推导任何修改 | 标记"知识库无法指导"，判定为不满足 |
