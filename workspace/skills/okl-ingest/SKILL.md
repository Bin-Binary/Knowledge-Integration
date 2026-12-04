---
name: okl-ingest
description: Use to create or refresh the first-pass Obsidian code knowledge base for one or more source repositories. Triggers on requests like "ingest this repo", "analyze this codebase into wiki notes", "build code-kb", "generate overview/architecture/submodules/flows", or "把仓库生成知识库".
---

# Obsidian KB Ingest

首次仓库分析。目标:先建有用的广度,再补聚焦的深度。

**始终配合 `okl-authoring` 写笔记。** 目录、frontmatter、页面形状、链接契约全部以 authoring 的 `references/` 为准。**阶段编排不在本文描述**——由 `okl-authoring/registry.yaml` 的 `pipelines.ingest` 定义,每个阶段的指导在 `okl-authoring/pipelines/ingest/*.md`。

若触发请求附带外部材料(对话粘贴文本,或文件路径),先按 `okl-authoring/pipelines/general/input-intake.md` 消化;每个 stage 动手写产出页前,按 `okl-authoring/pipelines/general/input-consume.md` 使用已消化的材料。没有材料则跳过,流程不变。

## `{kb-root}` 解析

进循环前先跑 `okl.mjs resolve` 定位(用法与返回值解读见 `using-okl`)。`found: false` + `source: default` 表示无既有知识库,`kbRoot` 即默认落点 `{cwd}/code-kb`——直接把该绝对路径作为 `{kb-root}` 用下去,目录随首页 `Write` 生成。`source: ambiguous`(多个候选)时才由用户选择。仅当源仓库根或摄入范围无法推断时才询问。

## `{repo}` 取值

**`{repo}` = 用户指定要 ingest 的那个目录的最后一级目录名。** 机械取用,不是命名题:

| `{repo-root}`(用户指定的 ingest 目录) | `{repo}` |
|---|---|
| `/xxxx/xxx/l2ss` | `l2ss` |
| `D:\work\OpenNSL-master\` | `OpenNSL-master` |

## 执行循环

用 helper 驱动——脚本在**与本 skill 同级**的 `using-okl` skill 下:`using-okl/scripts/okl.mjs`(不在本 skill 目录),命令清单与用法见 `using-okl`:

1. `pipeline status --repo {repo}` 看进度(每个 stage:done / ready / blocked)。
2. `pipeline next --repo {repo}` 获取下一个 ready stage + 它的 instruction 正文。
3. 按 instruction 用 authoring/references 写页——先 `scaffold {type}` 获取骨架文本,填好后 `Write` 到打印的目标路径(写前自查、不覆盖人工页)。
4. 无产物的自查型 stage(global-relate / backlinks)处理完后 `pipeline done {stage} --repo {repo}` 标记完成;有产物的 stage(含 global-synthesis)走 `exists` 闸门,文件落盘即自动判 done,无需手动标记。
5. 回到第 1 步,直到 `status` 全部 done。

默认连续跑完所有 stage,phase 间不暂停(除非用户显式要求逐步评审)。`coverage`/`backlinks` 完成后自动进入 `deep-dive`,不在这些边界停下等确认。

`deep-dive`:对 `candidate-flow.md` 每条流程调 `okl-deep-analysis`,产出该流程 `flows/{流程名}/` 的完整六件后把该行状态翻 `已深挖`。完成判据是机械的——某行无对应六件文件夹则判 not-done,不能靠手写状态或直接写流程页蒙混。表全绿本阶段才完成。详见 `pipelines/ingest/deep-dive.md`。

`global-synthesis` 是最后一个 stage:深挖完成后,agent 重读整个知识库,**综合重写** `index.md`(知识全貌预览)与 `system-architecture.md`(系统架构叙事)。这是 ingest 唯一允许对既有工作区页做综合重写的 stage;走 `exists` 闸门,两个文件都落盘才判完成。详见 `pipelines/ingest/global-synthesis.md`。

## 质量底线

- 代码与 README 冲突时以代码为准。
- 业务流程发现不止步于地形扫描;识别到的所有流程都记入 `candidate-flow.md`。
- 入口或依赖不清时标 `confidence: low`,不编造行为。
- 首扫幂等:对未变源码重跑产生等价笔记。
- 保留人工编辑:合并而非覆盖。
- `submodules/{topic}/` 的 `{topic}` 尽量中文命名,不照抄源码里的英文模块名/类名(规则与例子见 `pipelines/ingest/submodules.md`)。
- `submodules` 与 `deep-dive` 两个 stage 若用子 agent 提速,必须一个子 agent 对应一个 topic / 一条流程,且子 agent 必须自己运行脚本获取 instruction 和模板,不能由主 agent 预先摘录后直接提供(具体编排和 prompt 模板见对应 `pipelines/ingest/*.md`,不在此复述)。
