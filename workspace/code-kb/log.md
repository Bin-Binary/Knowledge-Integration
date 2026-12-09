# 知识库操作流水

> 只追加。每行记录一次有意义的写操作（stage / repo / topic / 产出 / 遗留）。

| 时间 | 操作 | 范围 | 产出与遗留 |
|---|---|---|---|
| 2026-12-10 | `submodules` stage，单 topic 六件套（本机无 `okl.mjs` scaffold，按 `templates/submodule/*` 与 `templates/constraints`、`templates/data-models` 骨架逐件手工落盘，未并行） | `repo=infra`，`topic=DeepAgent 中间件`（源码：`infra/deepagent/middlewares/` + 兼容门面 `infra/middlewares/deepagent_*.py`） | 新增 6 页：`repos/infra/submodules/DeepAgent 中间件/{overview,api-both,feature-coupling,state-transition,constrains,data-models}.md`。`state-transition` 保留（存在真实相位状态机）。**遗留悬空双链**：`repos/infra/overview`、`repos/infra/api-depend`、兄弟子模块 `DeepAgent 运行时`/`可观测性`/`受控执行后端`/`异常映射引擎`/`输入消毒管道` 尚未 ingest，等后续 `terrain`/`supplements`/`submodules` stage 接通；`candidate-flow` 与 `deep-dive` 未执行，故本页无相关流程页。 |
