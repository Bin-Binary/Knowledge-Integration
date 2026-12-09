---
info_id: "info_73aeedcf5a5967cb"
cognizer_id: "working_memory_agent"
topic: "sop_okl-query"
source: "chat://runtime/sess_0fkugk18mxge06xm#sop_okl-query"
trace_id: "tr_t2kjtg6vmxge0cx8"
---

# sess_0fkugk18mxge06xm (sop_okl-query)

## 核心摘要

> [!abstract] 一句话摘要
> [sop_okl-query] 来自 `chat://runtime/sess_0fkugk18mxge06xm#sop_okl-query` 的原始符号切片。

## 原始切片明细

<!-- summary: 技能 okl-query 完整 SOP 规程 -->
# Obsidian KB Query：只读上下文检索

## Overview

给 agent 的只读检索协议:需求理解、方案设计、定位实现、影响面判断、调试、评审、测试前,凡需要业务背景、代码流程、仓/子模块边界、契约、依赖、风险证据,先走这里再动手。

知识库的结构、frontmatter、页面形状、链接契约以 `okl-authoring/references/` 为准;本 skill 只负责**怎么检索**。

查询策略的唯一来源是 [`references/query-routing-table.md`](references/query-routing-table.md)。每次查询必须先读该表完成语义路由，再开始搜索。

## 只读边界

- 只读:不跑 ingest / update / deep-analysis,不写知识库。
- 知识库有缺口 → 写进 `knowledge_gaps` / `suggested_actions`,不去补页,除非用户明确要求写入类任务。
- 例外:去读源码把当前问题答完不算"写知识库",是只读检索的一部分(见 Step 6)。

## Workflow

1. **定位 `{kb-root}`**:跑 `okl.mjs resolve`(脚本与本 skill 同级,在 `using-okl/scripts/`,用法见 `using-okl`)。`found:false` → 报缺口,不臆造路径。`source:ambiguous` 或无库 → 问用户。
2. **语义匹配并选择路由(强制、先于任何搜索)**:完整读取 [`references/query-routing-table.md`](references/query-routing-table.md),从问题提取意图和实体,选择一个 `primary_route`;有多个意图时再选必要的 `secondary_routes`。检索前明确 route id、命中信号、入口页和首轮动作。不得先搜索、后倒推策略;不得用"通用检索"回避分类。
3. **按路由决定是否先建全局认识**:全局/多仓问题或路由入口包含全局视图时,先读 `index.md`、`global/architecture/system-architecture.md` 与 `global/architecture/coverage.md`;局部精确定位问题不机械加载。任一页缺失或仍是占位则跳过,继续用其余页;coverage 标"只地形扫描"或有待接合边时,答案不能下完整结论,写进 `knowledge_gaps`。
4. **定位锚点页**:把路由要求的实体(业务词/类/结构/字段/API/文件/模块/仓库/契约/协议/消息/topic/错误码/配置/别名)用 `rg` 在 `{kb-root}` 全文搜,命中 frontmatter(`title`/`aliases`/`sources`/关系字段)、标题、正文,得到一到几个锚点页。
5. **执行所选策略并沿关系边收敛**:严格按路由表的入口、检索动作、扩展规则和停止条件执行。沿 frontmatter 关系字段(`producer`/`consumer`/`depends-on`/`entry-point`/`related-*`)和正文双链/反链扩展。主路由控制检索边界,辅助路由只补缺失维度;每次扩展必须由实体、关系边或答案缺口驱动,不得扫描无关目录。`impact-analysis` 必须完成逐跳影响传播,不能读一两页就停。
6. **答案充分性与源码回溯检查(强制)**:路由表中的源码回溯条件与下方通用充分性检查取并集;任一命中就立刻读源码,读到满足该路由的完成条件再输出。
7. **按输出格式给结果**(见下)。

## 答案充分性检查:何时必须先读源码

出现下列任一症状,说明 KB 太浅,**先读源码补全认识,再输出答案**:

| 症状 |
|---|
| 没有页面命中用户说的业务词/实体/别名 |
| 命中页 `confidence: low` 或缺 `sources` |
| 命中页只讲职责/架构,答不出原因、效果、分支行为、字段语义、状态迁移、payload、收发逻辑、错误行为 |
| 问题提到的类/字段/API/消息/topic/配置/错误/源文件在命中页里没有 |
| 链到的 flow/契约/模块/工作区页彼此矛盾 |
| 点名了某个通信边界,但收发一方没有证据支撑 |

**强制流程,不是事后建议:**

- ❌ 不用现有内容拼接不完整答案。
- ❌ 不停下来问用户"要不要去读源码"——读源码是只读检索的一部分,直接去读。
- ✅ 从命中页 `sources` 起,顺双链到邻近页读 `sources`,再用 `rg` 搜抽出的实体,读到足以完整回答。
- ✅ 只输出一个已融合源码证据的完整答案:源码在「详细分析」正文逐个说明支撑了哪个判断;knowledge 页仍列进 `kb_evidence`,置 `source_lookup_performed: true`。
- 只有读完相关源码仍答不全,才带明确不确定性回答:在正文讲清还缺什么,写进 `knowledge_gaps`/`suggested_actions`——这两个字段是给知识库维护用的后续建议,不是把"去读源码"甩回给用户。

## 输出格式

先给紧凑 YAML 上下文包(只为可追溯,不塞 `query_mode`/`task_stage`/`depth`/`matched_entities`/`relevant_pages` 等内部路由元数据),再接直接回答问题的详细 Markdown。

```yaml
confidence: medium
source_lookup_performed: "{是否读取了源码，填 true or false}"
source_lookup_reason: "{为什么需要或不需要读源码;没读写 not needed}"
kb_evidence:
  - "[[path/to/relevant-page]]"
knowledge_gaps:
  - "{知识库缺口;没有则写 []}"
suggested_actions:
  - "{下一步建议;没有则写 []}"
```

````markdown
## 详细分析

{按问题自然组织正文。可用"受影响范围""原因链路""风险与不确定性""建议"等小标题,但不固定套用;问的是设计、定位、调试、测试或概念,就用更贴合的标题。}

{读了源码就在正文列出源码文件和它们支撑的判断。}
````

## 证据规则

- 不要只给结论:每个用于判断的知识库页、源文件都要出现在证据里——页进 `kb_evidence`,源码在正文说明。
- 结论从双链推出 → 正文标明"由链接推断"。
- 知识库与源码冲突 → 以源码为准,在回答里指出该页可能过时,**不要改它**。
- 证据不足 → `confidence: low`。
- 始终带 `source_lookup_performed` 和 `source_lookup_reason`。

## 知识库缺东西时

写 `knowledge_gaps` 和 `suggested_actions`。不要擅自跑 update 或 deep-analysis,除非用户要求。

## 遗留问题
- 待 3.2 阶段提炼概念节点与跨切片关联

---
**归属架构**：[[Unclassified_Architecture]]
