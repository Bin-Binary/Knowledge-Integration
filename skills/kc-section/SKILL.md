---
name: kc-section
description: 知识库验证切片采集子agent，采集目标日期内的代码提交，按标准格式输出切片数据。由kc-task调度调用，不独立触发。
temperature: 0.3
permissions:
  - read_workspace
  - write_workspace
  - execute_commands
---

# KC Section：切片采集

## 目的

采集目标日期内的代码提交，按标准格式输出切片数据，为后续 kc-repeat 验证提供任务清单，为 kc-checkpoint 对比提供原始 diff。

## 输入

| 参数 | 说明 |
|------|------|
| 日期 | `YYYYMMDD` 格式，用于确定输出文件路径 |
| 目标代码仓路径 | 本地代码仓的绝对路径 |
| 起始日期 | `YYYY-MM-DD` 格式，采集起始日期 |
| 结束日期 | `YYYY-MM-DD` 格式，采集结束日期 |

## 输出

- `check-history/[代码仓名]/[hash].md` — 每个提交的完整切片（变更文件 diff + 变更信息）
- `check-history/[日期]/log-section.md` — 本次验证的提交摘要清单

## 执行流程

### Step 1: 初始化输出文件

创建 `check-history/[日期]/log-section.md`，写入初始状态：

```yaml
---
status: 开始
task_date: YYYYMMDD
skill: kc-section
created: YYYY-MM-DD HH:mm
updated: YYYY-MM-DD HH:mm
---
```

### Step 2: 采集提交记录

1. 从目标代码仓路径中提取代码仓名（路径最后一段目录名）
2. 确保切片目录存在：`check-history/[代码仓名]/`
3. 执行 git log 采集目标日期范围内的提交记录：

```bash
git log --after=[起始日期] --before=[结束日期] --pretty=format:"%H|%s|%an|%ad" --date=short
```

4. 过滤无关提交：
   - 排除 Merge 开头的提交（Merge pull request / Merge branch 等）
   - 排除自动生成的提交（auto-generated / CI skip 等）
   - 只保留业务相关提交

### Step 3: 逐个处理提交

对每个有效 commit hash：

1. 检查 `check-history/[代码仓名]/[hash].md` 是否已有切片数据
2. **已有** → 跳过采集，复用已有数据
3. **未采集** → 执行采集：
   - `git show [hash]` 提取 diff 和元信息
   - `git show [hash] --stat` 提取变更文件列表
   - 将完整 diff + 元信息写入 `check-history/[代码仓名]/[hash].md`

切片文件格式：

```markdown
---
commit_hash: [hash]
author: [作者]
date: [日期]
message: [提交消息]
files_changed: [文件列表]
---

## 提交消息

[完整提交消息]

## 变更文件

[文件列表及统计]

## Diff

[完整 diff 内容]
```

### Step 4: 生成摘要清单

为每条提交生成一句话摘要（< 100 字），按标准格式写入 `log-section.md`：

```
commit_hash | 变更意图摘要
```

示例：

```
a1b2c3d4 | 更新构建工具版本从v2.1到v2.3
e5f6g7h8 | 新增fullcode编译阶段的环境变量配置
i9j0k1l2 | 修复mergegate门禁镜像引用错误
```

### Step 5: 完成输出

更新 frontmatter：

```yaml
---
status: 完成 | 异常
task_date: YYYYMMDD
skill: kc-section
created: YYYY-MM-DD HH:mm
updated: YYYY-MM-DD HH:mm
---
```

## 输出文件结构示例

### log-section.md

```markdown
---
status: 完成
task_date: 20260806
skill: kc-section
created: 2026-08-06 10:05
updated: 2026-08-06 10:10
---

## 目标代码仓

路径：D:\codehub\CI_project\OSN9800_CI
日期范围：2026-07-01 ~ 2026-07-07
有效提交数：3

## 提交摘要

a1b2c3d4e5f6789 | 更新构建工具版本从v2.1到v2.3
e5f6g7h8i9j0k1l | 新增fullcode编译阶段的环境变量配置
i9j0k1l2m3n4o5p | 修复mergegate门禁镜像引用错误
```

## 注意事项

- 日期范围建议单次不超过 7 天
- 每条提交摘要字数 < 100
- 切片数据持久化，同一 hash 只采集一次，后续验证直接复用
- 注意在操作前后，将状态写到输出文件的开头

## 异常处理

| 场景 | 处理方式 |
|------|----------|
| 指定日期范围内无提交 | status 设为"异常"，提示用户调整日期范围 |
| git show 失败 | 跳过该提交，记录异常，继续其他提交 |
| 切片目录写入失败 | status 设为"异常"，记录错误信息 |
