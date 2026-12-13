---
info_id: "info_bc2508732baefb85"
cognizer_id: "working_memory_agent"
topic: "infra_step7_repo_usecases_scenarios"
source: "chat://runtime/sess_b03p5jlomxlubwdv#infra_step7_repo_usecases_scenarios"
trace_id: "tr_150bahkgmxlucsyj"
---

# sess_b03p5jlomxlubwdv (infra_step7_repo_usecases_scenarios)

## 核心摘要

> [!abstract] 一句话摘要
> [infra_step7_repo_usecases_scenarios] 来自 `chat://runtime/sess_b03p5jlomxlubwdv#infra_step7_repo_usecases_scenarios` 的原始符号切片。

## 原始切片明细

<!-- summary: Step#7 将 24 条 candidate-flow 归并为 11 个仓内行为场景，落盘 usecases/*.md，8 字段 frontmatter + 双向链 -->
Step#7 repo-usecases 决策与落盘口径（infra）：
1) 场景归并规则：按 candidate-flow.md 24 条流程 → 归并为 11 个「可独立理解」行为场景（非一流程一文件，遵循 pipeline 原文「归并本仓可独立理解的行为场景」）。
2) 11 场景映射（场景文件 → 覆盖流程行号）：
   装配并执行受控子智能体 → 1,3；编排中间件洋葱链 → 2；模型实例化与灾备切换 → 4,5,6；结构化输出容错与输入清洗 → 7,8；工具技能与MCP能力供给 → 9,10,11,12；受控文件与Shell命令执行 → 13,14,15；遥测采集与事件总线发布 → 17,18；统一异常捕获与映射 → 19；上下文窗口折叠 → 16；向量检索记忆与质量评估 → 20,21,22；Git操作与思考规划工具 → 23,24。
3) 模板字段（templates/repo-usecase.template.md）：frontmatter = title/type:repo-usecase/created/updated/repo/sources/confidence/status/entry-point/domain；正文骨架 = 业务流程概览（流程列表+flowchart）→ 整体架构(sequenceDiagram) → 前置约束 → 详细业务流程（步骤标签四类：自由新增|照搬或调用|模糊待澄清|需进一步拆解）→ 输入输出 → 异常与边界 → 相关页面。
4) 12 个 submodule overview 已实证存在（JSON容错修复中间件/受控文件系统后端/子智能体装配与中间件链/工具自发现注册/本地沙箱与权限守卫/模型灾备切换中间件/模型适配器/横切治理中间件/输入清洗与JSON修复管道/运行时工厂与执行器/运行时配置规范/韧性聊天模型包装），链路全部可闭合。
5) 工具缺口延续：glob **/okl.mjs 全域 No files found；/skills/okl-authoring 仅含 SKILL.md/pipelines/references/registry.yaml/templates，无 scripts/ → scaffold repo-usecase 与 pipeline done 均不可执行，改用 templates/repo-usecase.template.md 等价落盘。

## 遗留问题
- 待 3.2 阶段提炼概念节点与跨切片关联

---
**归属架构**：[[Unclassified_Architecture]]
