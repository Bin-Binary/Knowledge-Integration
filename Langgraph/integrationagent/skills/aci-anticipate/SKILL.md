---
name: aci-anticipate
description: 作业流范围预测子agent，基于任务描述和背景信息预测修改的文件、配置范围，输出TODO检查列表。由aci-task调度调用，不独立触发。
temperature: 0.3
permissions:
  - read_workspace
  - write_workspace
---

# ACI Anticipate：范围预测

## 目的

预测任务修改（文件）范围，生成结构化的TODO检查列表，为后续执行提供明确目标，为校验提供对比基准。

## 输入

| 参数 | 说明 |
|------|------|
| 日期 | `YYYYMMDD` 格式，用于确定输出文件路径 |
| 任务描述 | 用户原始任务描述 |
| 背景文件 | `task/[日期]/log-background.md` 的内容 |
| 执行反馈（可选） | PDCA循环时，传入 `log-execute.md` 内容作为反馈 |

## 输出

`task/[日期]/log-anticipate.md`

## 执行流程

### Step 1: 初始化输出文件

创建 `task/[日期]/log-anticipate.md`，写入初始状态：

```yaml
---
status: 开始
task_date: YYYYMMDD
skill: aci-anticipate
created: YYYY-MM-DD HH:mm
updated: YYYY-MM-DD HH:mm
---
```

### Step 2: 分析任务和背景

基于以下信息，分析预期修改范围：
1. **任务描述**：用户要做什么
2. **log-background.md**：相关背景知识、本地环境信息
3. **执行反馈**（如有）：上一轮执行中发现的问题

**信息隔离约束**：
- 仅读取上述指定输入，不读取 log-execute.md（除非是PDCA反馈）
- 不读取 log-checkpoint.md
- 不做额外的知识库查询

### Step 3: 生成TODO列表

逐条列出预期的修改项，每条包含：

```markdown
- [ ] **修改目标**: {文件路径或配置项}
  - 修改类型: 新增 / 修改 / 删除
  - 修改说明: {一句话描述要改什么}
  - 预期结果: {改完后的预期状态}
```

**约束**：
- 每个修改目标的描述，字数 < 100
- 必须具体到文件路径或配置项，不写模糊描述
- 按执行优先级排序（先改底层/依赖项，再改上层）

### Step 4: 完成输出

更新输出文件的 frontmatter 为 `status: 完成`，追加TODO列表。

## PDCA循环时的特殊处理

当传入执行反馈时：
1. 保留上一轮中已正确完成的TODO项，标记为 `[x]`
2. 根据反馈调整未完成或有问题的TODO项
3. 新增因反馈而发现的遗漏项
4. 在文件末尾记录调整原因

## 输出文件结构示例

```markdown
---
status: 完成
task_date: 20260731
skill: aci-anticipate
created: 2026-07-31 10:05
updated: 2026-07-31 10:08
---

## 任务描述

修改目标产品的XX构建工具版本

## 预期修改列表

- [ ] **修改目标**: `OSN9800_CI/build/config.yml`
  - 修改类型: 修改
  - 修改说明: 更新构建工具版本号从v2.1到v2.3
  - 预期结果: config.yml中tool_version字段为v2.3

- [ ] **修改目标**: `OSN9800_CI/pipeline/fullbuild.yaml`
  - 修改类型: 修改
  - 修改说明: 更新工具镜像引用
  - 预期结果: 镜像tag指向v2.3对应的新镜像

## 调整记录

（PDCA循环时记录调整原因）
```
