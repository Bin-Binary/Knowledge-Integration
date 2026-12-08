# 知识库变更流水

## 2026-12-08 · 首轮 ingest（仓库：infra）

- 范围：`sources/infra` 全量源码树（根级 8 个模块 + backends / deepagent / deepagent.middlewares / llm / llm.strategies / middlewares / mcp / observability / skills / tools / vector）。
- 阶段执行：terrain → submodules → candidate-flows → repo-usecases → supplements → global-relate → backlinks → deep-dive → global-synthesis。
- 新增页面（95 页）：
  - 仓内骨架：`repos/infra/overview.md`、`architecture.md`、`candidate-flow.md`。
  - 补充页 9 类：`glossary.md`、`api-surface.md`、`api-depend.md`、`data-models.md`、`specifications.md`、`constraints.md`、`resource-analysis.md`、`human-interfaces.md`、`repo-usecase.md`。
  - 子模块 7 个（六件套/五件套）：受控执行后端、深度智能体运行时、模型适配与容灾、异常体系与映射、横切治理中间件、工具与扩展注册、可观测性与质量治理。
  - 流程 6 条（每条六件套）：Worker装配与执行链、模型调用容灾与降级、异常映射与失败上下文、受控文件读写与路径校验、沙箱命令执行与护栏、工具聚合与注册发现。
  - 仓内用例：`usecases/装配并执行受控任务.md`、`usecases/沙箱内读写与命令执行.md`。
  - 工作区视图：域 3（Agent运行时域、受控执行域、异常治理域）、契约 3（DeepWorkerSpec装配契约、工具供给契约、失败上下文契约）、用例 2（受控Agent任务执行、任务失败降级与上报）。
  - 全局：`index.md`、`global/architecture/system-architecture.md`、`global/architecture/coverage.md`。
- 校验动作：frontmatter 必备字段全量扫描、wikilink 目标存在性校验、孤儿页补入链（flow 主干流程 ↔ 五件、子模块 overview ↔ 成员）、`repo: infra/sources` 归一为 `repo: infra`、缺失目标链接重定向到已存在页面。
- 遗留：`FailureContext` 定义未在工作区定位；无打包元数据与测试；README 旧路径与代码不一致（以代码为准）。

## 2026-12-08 · lint 健康检查与自动修复（okl-lint）

- 范围：`code-kb` 全库 98 页 / 756 条 wikilink。
- 修复（元数据与链接，未改正文语义）：
  - `submodules/可观测性与质量治理/overview.md` 补 `sources`（log_execution / ShannonEntropyMetric / InputSanitizationPipeline / TwoStageQualityEvaluator）。
  - `depends-on` 归一为页面引用：`受控执行后端`（`infra/submodules/X` → `infra/X`）、`工具与扩展注册`（去掉 flow 项 → `[]`）、`异常体系与映射`（去掉代码路径项 → `[]`）、`模型适配与容灾`（改为 `infra/可观测性与质量治理`）、`横切治理中间件`（`infra/异常映射与失败上下文` → `infra/异常体系与映射`，补可观测性）、`深度智能体运行时`（补 `infra/模型适配与容灾`）、`repos/infra/overview` 与 `可观测性与质量治理/overview` 显式写 `depends-on: []`。
  - 契约 frontmatter 去散文化：`工具供给契约`、`失败上下文契约` 的 `producer/consumer` 改为纯仓名（说明留在正文）。
  - 36 条流程页补 `entry-point`（取各流程主干 entry，`path:func()` 列表格式）。
  - 24 条流程页补 `related-contracts` 并在主干流程正文补「关联契约」双链（Worker装配→DeepWorkerSpec、异常映射/模型容灾→失败上下文、工具聚合→工具供给）。
  - 反向双链补齐：`异常体系与映射`、`模型适配与容灾`、`可观测性与质量治理` 增加「依赖方」入链；`repos/infra/overview` 增加「相关契约」入链。
- 结果：断链 0、孤儿 0、frontmatter 错误 0、模板 section 缺失 0、陈旧 sources 0；剩余 12 条 `related-contracts` 缺失因对应契约页不存在，记入 `global/architecture/coverage.md` 盲区。
