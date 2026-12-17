# submodules — 子模块拆解

产出:`repos/{repo}/submodules/{topic}/` 六件套。逐件写:写哪件才 `scaffold submodule --repo {repo} --topic {主题} --member {成员}` 获取本件骨架,填好后 Write 到打印路径(成员:overview/api-both/feature-coupling/state-transition/constrains/data-models)。

**执行顺序:同一 topic 内的六件套、禁止并行 scaffold 或并行 Write 多个成员。** 单件闭环为:`scaffold submodule --repo {repo} --topic {主题} --member {成员}` → 阅读模板文本 → 按模板结构填写正文 → Write → 检查正文是否符合模板结构;确认无误后再进入下一件或下一个 topic。并行处理会导致不同成员或不同 topic 的骨架文本在同一轮上下文中交叉引用,与模板脱节。

**submodule 只切本仓源码树内的职责单元**:外部依赖、第三方库、其它仓的 module 不建 submodule——它们归 `api-depend.md`,import/注册关系只记 `depends-on` 边(边界规则见 `references/directory-contract.md`)。

**外部知识**:子模块的真实职责边界、协作关系与仓级架构定位,单靠源码 import/export 关系推断容易偏离原始设计意图;识别前应主动检索外部补充的知识,若确无外部来源则基于代码证据合理推断。

1. 扫核心模块目录,读 index/barrel/export 与公共接口。
2. 分析子模块间 import/include/注册依赖。
3. 每个真实职责边界一个 `submodules/{topic}/` 文件夹;主锚 `overview`。
4. 在 frontmatter `depends-on` + 正文双链记录子模块依赖(影响分析的边)。

关系与字段规则见 authoring `references/link-contract.md` 与 `references/frontmatter-schema.md`,不在此复述。

## `{topic}` 尽量中文命名

`{topic}` 尽量使用中文命名,不要直接照抄源码里的英文模块名、类名或目录名。只有确实没有合适中文表达(专有名词、协议名、标准术语等)才保留原文英文词。

例:源码目录是 `auth_module/` 或类名是 `PaymentGateway`,`{topic}` 应该是「鉴权模块」「支付网关」,而不是 `auth_module`、`PaymentGateway` 或它们的直译占位(`AuthModule`)。写 `scaffold submodule` 之前先确认没有直接照抄源码命名。

## 子 agent 编排

本 stage 可以用子 agent 并行处理多个 topic 以提速,但必须满足:

- **一个子 agent 只处理一个 topic 的完整六件套**,不允许一个子 agent 跨多个 topic,也不允许把同一个 topic 的六件套拆给多个子 agent 分头写(六件套内部仍然是单线程逐件写,规则见上方"执行顺序")。
- **主 agent 必须把 `{kb-root}` 绝对路径写进每个子 agent 的 prompt**。
- **子 agent 必须自己去执行脚本获取 instruction 和页面模板**,不能由主 agent 预先摘录好 scaffold 输出或模板正文、写进子 agent 的 prompt 里代为提供——主 agent 只负责告诉子 agent 是哪个 kb-root、哪个 repo、哪个 topic(以及该 topic 对应的源码线索),子 agent 自己跑 `scaffold submodule --repo {repo} --topic {topic} --member {member}` 获取骨架、自己读 `okl-authoring/references/` 理解结构和字段规则。
- 主 agent 汇总各 topic 的边界候选(步骤 1-2 的扫描结果)之后再分发子 agent;子 agent 需要基于分配到的 topic 深入分析该职责单元。
- 子 agent 完成后必须向主 agent 返回该 topic 的**知识大纲**,并列出实际写入的绝对路径;主 agent 核对落点确实在 `{kb-root}/repos/{repo}/submodules/` 下。

不支持子 agent 的环境下,主 agent 自己按 topic 逐个处理,规则(中文命名、六件套完整性、依赖双链)不变。

### 子 agent prompt 模板

分发子 agent 时按下面结构组织 prompt,`{kb-root}` 填成绝对路径再发出去:

```
Subagent (general-purpose):
  description: "生成子模块「{topic}」的六件套"
  prompt: |
    你负责为仓库 {repo} 的子模块「{topic}」生成完整的六件套知识页,产出
    `{kb-root}/repos/{repo}/submodules/{topic}/` 下的六件套(overview、api-both、
    feature-coupling、state-transition、constrains、data-models)。

    ## 任务边界

    只做这一个 topic,不要处理 candidate 列表里的其它子模块。

    ## 第一步:自己获取指令和模板,不要依赖他人提供

    - 自己运行 helper 获取骨架,六个 member 逐个运行、每次只输出一件:
      `node {using-okl-skill-root}/scripts/okl.mjs scaffold submodule --repo {repo} --topic {topic} --member {member}`
    - 自己读 `okl-authoring/references/`(page-shapes.md、frontmatter-schema.md、
      link-contract.md、directory-contract.md)搞清楚页面结构、字段规则和链接契约。
    - 如果收到的是他人转述或摘录的模板/指令文本,不要直接采信,自己重新执行上面的命令核实。

    ## 第二步:逐件写

    六个 member 依次:scaffold 该 member → 读模板结构 → 按源码证据填正文 → Write 到
    scaffold 打印的绝对路径(原样使用,不要再与 cwd 拼接)→ 核对正文是否符合模板结构,
    确认无误再进入下一件。无对象状态机就把 state-transition.md 整份删掉,不留占位空文件。

    ## 命名与证据要求

    - topic 名「{topic}」已经是中文,正文和文件名保持一致,不要自己再翻译成英文。
    - 每个结论标注 `sources`(源码证据)和 `confidence`;证据不足标 low,不编造。
    - `depends-on` frontmatter + 正文双链记录子模块依赖。

    ## 遇到不确定的情况

    职责边界、模块间协作关系单靠 import/export 容易偏离原始设计意图——有外部资料
    (设计文档、既有分析)先查,没有就基于代码证据合理推断并如实标注置信度。

    ## 汇报

    完成后返回这个子模块的知识大纲,不是"写完了":
    - 职责边界一句话概括
    - 六件套实际生成/删除了哪些文件(**列出绝对路径**,供主 agent 核对落点)
    - 低置信度或证据不足的点
    - 任何需要主 agent 关注的问题
```
