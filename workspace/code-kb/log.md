# 知识库写入日志

## 2026-12-08 · infra 首版摄入（ingest v1）

- **地形扫描**：`sources/infra` 全量扫描 —— 57 个 `.py` + 5 个 `.md`，8 个子包（`llm`/`deepagent`/`backends`/`tools`/`mcp`/`skills`/`observability`/`vector`）+ 兼容层 `middlewares/` + 7 个顶层模块。无 `pyproject.toml`/`setup.py`/`tests/`（已登记为盲区）。
- **产出**：`repos/infra/overview.md`、`architecture.md`、`candidate-flow.md`、`glossary.md`、`specifications.md`、`constraints.md`、`api-surface.md`、`api-depend.md`、`data-models.md`。
- **子模块六件套**：`deepagent运行时`（6 件，含 state-transition）、`llm容灾适配`、`受控后端与沙箱`、`工具与扩展接入`、`可观测性与向量存储`、`异常映射与净化质量`（各 5 件）。
- **流程深挖**：`llm调用容灾链`、`worker构建与中间件装配`、`受控文件与命令执行`（各 6 件套）；其余 6 条流程登记为「待深挖」于 `candidate-flow.md`。
- **全局页**：`global/architecture/system-architecture.md`、`global/architecture/coverage.md`、`index.md`。
- **判定不适用**：`resource-analysis`、`human-interfaces`（库包无构建产物/无 CLI）。
- **修正**：`api-surface.md` 的 `sources` 前缀由物理路径 `sources/infra/...` 改为仓内相对形式；`flows/llm调用容灾链/自查报告.md` 修正一处指向不存在页 `repos/infra/api-both` 的双链为 `repos/infra/api-surface`。
- **遗留**：`FailureContext`/`ClassifiableErrorProtocol` 的类型定义在仓外，异常映射字段全集仅 `medium`；容灾无结构化指标（待接合边），详见 `global/architecture/coverage.md`。
