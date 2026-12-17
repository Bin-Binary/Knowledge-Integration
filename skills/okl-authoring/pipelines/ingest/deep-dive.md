# deep-dive — 按清单顺序自动深挖

`candidate-flow.md` 是唯一追踪表。按表中 `分析顺序` 串行深挖每条流程,每完成一条把该行 `状态` 翻 `已深挖`;表全绿本 stage 才完成。

每条流程的深挖**只有一条途径**:对该流程跑 `okl-deep-analysis`(它自己是一条 pipeline),产出 `repos/{repo}/flows/{流程名}/` 下的完整六件。`已深挖` 不是可手敲的文本标记——本 stage 的完成判据是机械的(`tracksEachProduces: deep-analysis`):某行状态记 `已深挖` 却没有对应六件文件夹,该行判 not-done,pipeline 会把 deep-dive 原样递回来,直到六件齐。

「流程多、我已通读代码,直接写流程页更省事」不是跳过 deep-analysis 的理由:不跑 deep-analysis 就没有那六件,stage 判不过,ingest 不算完成。

## 子 agent 编排

- **一条流程唯一一个专职子 agent**,不允许一个子 agent 处理多条流程,也不允许多个子 agent 同时处理同一条流程。
- **主 agent 必须把 `{kb-root}` 绝对路径写进每个子 agent 的 prompt**。
- **子 agent 必须自己调用 `okl-deep-analysis` skill 驱动分析过程**,不能由主 agent 把 deep-analysis 的阶段指令预先摘录、直接提供给子 agent——子 agent 自己按 `pipeline next --repo {repo} --pipeline deep-analysis --topic {流程名} --kb-root {kb-root}` 一步步获取 stage 指令、自己读 `okl-authoring/references/`。
- 只给子 agent:一个流程名、入口/接口证据、相关仓库根、`{kb-root}`(绝对路径)。除此之外的指令、模板、页面结构规则都由子 agent 自己运行脚本/读 references 获取。
- 子 agent 完成后必须返回该流程的摘要(做什么、入口在哪、主干怎么走、六件套实际写入的**绝对路径**、涉及的跨边界契约与置信度、低置信或证据不足的点);主 agent 据此检查失败写入、缺失证据、低置信缺口,并核对落点确实在 `{kb-root}/repos/{repo}/flows/` 下。

不支持子 agent 的环境下,主 agent 自己按 `分析顺序` 逐条串行跑 `okl-deep-analysis`,规则不变。

### 子 agent prompt 模板

分发子 agent 时按下面结构组织 prompt,`{kb-root}` 填成绝对路径再发出去:

```
Subagent (general-purpose):
  description: "对流程「{流程名}」执行 deep-analysis"
  prompt: |
    你负责对流程「{流程名}」执行完整的 deep-analysis,产出
    `{kb-root}/repos/{repo}/flows/{流程名}/` 下的六件套(调用树、主干流程、分支主题、
    跨边界数据流、数据结构、自查报告)。

    ## 任务边界

    只做这一条流程,不要处理 candidate-flow.md 里的其它流程。

    ## 唯一途径:自己调用 okl-deep-analysis skill

    不要自己直接读代码写六件套页面。你必须调用 `okl-deep-analysis` 这个 skill 来
    驱动整个分析过程——它自己是一条 pipeline,按
    `node {using-okl-skill-root}/scripts/okl.mjs pipeline next --repo {repo} --pipeline deep-analysis --topic {流程名}`
    一步步获取下一个 ready stage 的 instruction,一次只做一件、不并行不批量铺开六件。
    **始终配合 `okl-authoring` 写笔记**,目录/frontmatter/页面形状/链接契约以它的
    `references/` 为准。

    你会得到:流程名「{流程名}」、入口/接口证据、相关仓库根、`{kb-root}`。除此之外的
    指令、模板、页面结构规则自己跑脚本/读 references 获取,不要依赖他人提供,也不要
    直接采信他人转述的模板/指令文本。

    ## 完成判据

    六件都要有:调用树、主干流程、分支主题(可多个)、跨边界数据流、数据结构、自查
    报告。跑完 deep-analysis 的 pipeline 到底才算数——不能因为流程看起来简单、已经
    大致理解了源码,就跳过某几件或者直接手写流程页替代。

    ## 遇到不确定的情况

    入口/协议消息对端找不到就在契约页标 `status: partial`,别编造对端。发现流程范围
    或边界不是预想的那样、和别的流程高度重叠把握不准怎么切,停下来在报告里说明,不要
    在不确定的情况下强行继续编写。

    ## 汇报

    完成后返回:
    - 这条流程的一句话摘要(做什么、入口在哪、主干怎么走)
    - 六件套实际写入的文件(**列出绝对路径**,供主 agent 核对落点)
    - 任何需要主 agent 关注的问题
```
