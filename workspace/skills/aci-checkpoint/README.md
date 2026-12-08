---
name: aci-checkpoint
description: 作业流校验检查子agent，根据预测列表和执行结果逐条对比，校验异常项和遗漏项。由aci-task调度调用，不独立触发。
temperature: 0.3
permissions:
  - read_workspace
  - write_workspace
---

# ACI Checkpoint：校验检查

## 目的

根据预测的TODO列表和实际执行结果，逐条对比检查是否有遗漏、未完成或与预期不符的修改项，确保任务质量。

## 输入

| 参数 | 说明 |
|------|------|
| 日期 | `YYYYMMDD` 格式，用于确定输出文件路径 |
| 预测文件 | `task/[日期]/log-anticipate.md` 的内容 |
| 执行文件 | `task/[日期]/log-execute.md` 的内容 |

## 输出

`task/[日期]/log-checkpoint.md`

## 执行流程

### Step 1: 初始化输出文件

创建 `task/[日期]/log-checkpoint.md`，写入初始状态：

```yaml
---
status: 开始
task_date: YYYYMMDD
skill: aci-checkpoint
created: YYYY-MM-DD HH:mm
updated: YYYY-MM-DD HH:mm
---
```

### Step 2: 逐条对比

对 `log-anticipate.md` 中的每个TODO项：

1. 在 `log-execute.md` 中查找对应执行结果
2. 对比预期结果与实际结果
3. 判定是否通过

**信息隔离约束**：
- 仅读取 log-anticipate.md 和 log-execute.md
- 不读取 log-background.md
- 不做额外知识库查询或源码探索

### Step 3: 检查遗漏

检查是否存在以下遗漏：

1. **anticipate 列出但 execute 未执行**：标记为遗漏
2. **execute 执行了但 anticipate 未预测**：标记为额外修改
3. **预期结果与实际不符**：标记为偏差

### Step 4: 输出校验结果

每条结果格式：

```markdown
- [通过/未通过] **{修改目标}**
  - 预期: {log-anticipate中的预期结果}
  - 实际: {log-execute中的实际结果}
  - 偏差说明: {如有偏差，说明原因}
```

汇总判定：

```markdown
## 校验结论

- 通过项: X/Y
- 未通过项: {列出}
- 最终判定: 通过 / 未通过
```

### Step 5: 完成输出

- 全部通过 → `status: 完成`
- 存在未通过项 → `status: 异常`

## 输出文件结构示例

```markdown
---
status: 完成
task_date: 20260731
skill: aci-checkpoint
created: 2026-07-31 10:15
updated: 2026-07-31 10:18
---

## 逐项校验

- [通过] **OSN9800_CI/build/config.yml**
  - 预期: tool_version字段为v2.3
  - 实际: tool_version: v2.3
  - 偏差说明: 无

- [通过] **OSN9800_CI/pipeline/fullbuild.yaml**
  - 预期: 镜像tag指向v2.3对应的新镜像
  - 实际: image tag已更新为v2.3
  - 偏差说明: 无

## 校验结论

- 通过项: 2/2
- 未通过项: 无
- 最终判定: 通过
```

## PDCA循环触发

当最终判定为"未通过"时，aci-task 将触发PDCA循环：
1. 将本文件中未通过项的详细信息反馈给 aci-anticipate
2. aci-anticipate 更新TODO列表
3. aci-execute 重新执行
4. aci-checkpoint 再次校验
