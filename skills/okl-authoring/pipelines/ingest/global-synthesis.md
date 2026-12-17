# global-synthesis — 全局综合(综合重写知识全貌预览 + 系统架构叙事)

ingest 收尾 stage。深挖完成后,agent 重读当前整个知识库,综合出两份顶层全局视图并写回:

1. **`index.md`——知识库全貌预览**。
2. **`global/architecture/system-architecture.md`——系统架构叙事**。

这是 ingest 流程里**唯一允许对既有工作区页做综合重写**的 stage。二者都从已沉淀的可追溯事实综合而来,不凭空臆测。

## 第一步:重读当前库骨架

先读入当前知识库的骨架,形成"库里现在有什么、彼此如何咬合"的整体理解:

- 各仓 `repos/*/overview.md`、`repos/*/architecture.md`
- `global/domains/`、`global/contracts/`、`global/use-cases/`
- `repos/*/candidate-flow.md` 与已深挖的 `repos/*/flows/`
- `global/architecture/coverage.md`(覆盖深度、待接合边、盲区)

## 第二步:综合重写 `index.md`(知识全貌预览)

index.md 不是只放链接的目录,而是知识库的预览:用叙事讲清当前库覆盖了哪些业务与系统、有哪些核心业务域、核心流程和跨边界契约,读者读完这一页就能对"库里现在有哪些知识"建立整体认识。链接是导航手段,叙事才是主体。

按模板结构**综合重写**(不是在旧内容后追加新仓一段):新加入的仓自然融入整体叙事,与已有内容的关系(同域、上下游、共享契约)在重写时体现。首次运行先 `scaffold index --title {知识库标题}` 获取骨架;后续增量重写时读现有 `index.md` 了解上一版结构,再基于最新库内容重写。

内容要求见 `templates/index.template.md` 各节撰写指引。不在 index.md 里生成依赖图、影响范围等派生数据——那些由 query 即时推导。

## 第三步:综合重写 `system-architecture.md`(系统架构叙事)

system-architecture 是系统架构的综合叙事+架构图,回答"这些系统在架构上如何咬合"。与 index 的分工:index 覆盖全,答"库里有哪些知识";system-architecture 答"架构上如何组合"。

已存在则综合重写,使新 ingest 的仓纳入架构叙事;不存在则新建,首次运行用 `scaffold system-architecture` 获取骨架。

从各仓 `architecture.md`、`global/contracts/`、`global/domains/`、`global/use-cases/` 和 coverage 的待接合边综合派生架构结构。多仓时描述跨仓协作与依赖;单仓时描述该系统自身的架构组织。不把局部当全局,不编造未接合的对端。

## 完成判据

本 stage 走 `exists` 闸门,机械判定:`index.md` 与 `global/architecture/system-architecture.md` 两个文件都存在即自动判 done,无需手动 `pipeline done`。两者都只有本 stage(或 `okl-update`)写过才存在——知识库没有预建步骤,不写就过不了闸门。

闸门只机械校验文件在不在,不校验内容质量。因此仍须实打实完成两份综合重写:

- 重读当前库骨架后,`index.md` 写成反映最新全貌的预览,不得漏掉本次新增的仓;
- `system-architecture.md` 综合重写,新 ingest 的仓已纳入架构叙事。

只建两个空文件骗过闸门,等于没做本 stage。

「各视图页里都有了,顶层综合意义不大」不是省略本 stage 的理由:各视图页是分散的局部知识,index 与 system-architecture 是仅有的两份不必逐页翻阅即可读到的知识库整体视图。
