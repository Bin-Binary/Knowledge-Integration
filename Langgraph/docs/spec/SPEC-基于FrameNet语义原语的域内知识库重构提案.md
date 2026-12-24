# SPEC：框架语义驱动的知识层重构（Frame-Semantic Knowledge Layer）

> **归档路径**：`docs/spec/SPEC-框架语义驱动的知识层重构.md`  
> **主责组件**：`components/internal_knowledge`（存储、构建与确定性激活）、`components/planning`（规划）  
> **协同模块**：`infra/budget`（预算解析）、`components/reflection`（反思冒泡）、`skills/okl-authoring`（ingest 模板）  
> **状态**：**里程碑 1 定稿（Milestone 1 Frozen · v1.0）**  
> **v1.0 里程碑变更**：  
> 1. 解决 v0.4 §9 全部 5 项待决问题（Q1–Q5），锁定**三层归档形态（`frames/` + `lex_units/` + `instances/` + 派生 `publish/anno_index.json`）**与出边分布式内聚结构（`information/` 已于 v2 退役，见 §0.2/§0.3 修订）；  
> 2. 剥离组件内部重型求解（`application/` 阶段），确立**“一阶静态认知前缀激活（零 LLM） ➔ 二阶原文切片惰性水合”**的渐进式披露检索范式；  
> 3. 明确 `nltk` / `nltk_data` 的离线种子源与运行期零 I/O 词形还原边界（彻底废除外部测试 Markdown 索引表依赖）；  
> 4. 引入《FrameNet II: Extended Theory and Practice》第 2 章拆分与合并准则，固化构建期（新建/更新）、删除期与查询期的全生命周期工程契约；  
> 5. 追加**三项运行期安全保险丝**（`draft/verified` 准入状态位、单写者多读者并发锁、`verify_integrity()` 自愈健康检查）。  
> **基线证据**：R5 全通关实测 `sess_r5_20261217`（`docs/reports/长程任务分析报告5.md`）  
> **两条不可逾越的硬约束**：① **证据不可压缩，只压缩索引**；② **单一事实源（SSOT）+ 派生索引，禁止双份维护**。

---

## schema设计
### 三层架构目录
```
project_root/
├── frames/                                  # 【场景层】文件名即 frame_name 自标识
│   ├── File_download.json
│   └── Code_linking.json
├── lex_units/                               # 【链接层】文件名即 lu 自标识
│   ├── download.v.json
│   └── link.v.json
├── instances/                               # 【实例层】文件名即 source_info_id 自标识（内部每行一个 anno_id）
│   └── info_3709839d757f4966.jsonl
├── publish/                                 # 【派生投影区】可全量重建，禁止手工编辑
│   └── anno_index.json                      # anno_id ➔ 实例定位反向索引（C3 校验锚点）
└── .shadow/                                 # 【影子发布区】派生投影先写此处再原子换入，避免读到半截文件

```
### 场景层: 
```
{
  "frame_name": "File_download",
  "definition": "从远程源获取文件、依赖包或构建产物的正常下载执行流程。",
  "is_lexical": true,
  "status": "verified",
  "frame_elements": [
    {
      "name": "Source",
      "definition": "下载文件的远程源地址或仓库（如 <URL>）。",
      "is_core": true
    },
    {
      "name": "Theme",
      "definition": "被下载的具体文件、依赖包或产物对象。",
      "is_core": true
    },
    {
      "name": "Count",
      "definition": "待下载文件列表的数量或规模（如 <NUM>）。",
      "is_core": false
    }
  ],
  "lex_units": [
    "download.v"
  ],
  "relations": [
    {
      "relation_type": "Precedes",
      "target_frame": "Download_failure",
      "note": "正常发起下载流程后，若网络或权限异常可能演变为下载失败"
    }
  ],
  "source_info_ids": ["info_3709839d757f4966"]
}
```
```
{
  "frame_name": "Download_failure",
  "definition": "在尝试从远程源获取文件或资源时发生中断、拒绝连接或找不到的异常场景。",
  "is_lexical": true,
  "status": "verified",
  "frame_elements": [
    {
      "name": "Target_resource",
      "definition": "下载失败的目标文件或资源路径（如 <URL>）。",
      "is_core": true
    },
    {
      "name": "Error_reason",
      "definition": "导致下载失败的具体错误原因或状态描述（如 connection refused）。",
      "is_core": true
    },
    {
      "name": "Source",
      "definition": "发生下载失败的远程服务器或源仓库。",
      "is_core": false
    }
  ],
  "lex_units": [
    "download.v"
  ],
  "relations": [
    {
      "relation_type": "Is Causative of",
      "target_frame": "Build_failure",
      "note": "关键依赖下载失败会直接导致后续构建中断"
    }
  ],
  "source_info_ids": ["info_998123aabbccdde0"]
}

```
#### 字段工程作用说明

## 一、 核心身份与控制字段
* **`frame_name` (`"File_download"` / `"Download_failure"`)**：**全局场景唯一主键**。与链接层 `bound_frames[].frame_name` 及 `annotations[].frame_name` 严格一致，作为知识图谱节点 ID 和文件命名依据（`frames/<frame_name>.json`）。
* **`definition`**：**场景语义边界定义**。用于在多场景冲突消解时（例如同一个 `download.v` 既绑定了正常下载又绑定了下载失败），注入大模型（LLM）提示词中，辅助模型判断当前日志行究竟属于正常流程还是异常报错。
* **`is_lexical` (`true`)**：**词元触发模式开关**。标识该场景必须由 `lex_units` 列表中的具体词汇显式触发，避免无触发词的抽象框架在日志解析时被全量扫描，降低计算开销。
* **`status` (`"verified"`)**：**规则生命周期门禁**。用于解析引擎启动时的加载过滤，确保只有经过校验的 `verified` 场景才会在线上生效，隔离草稿（`draft`）或已废弃（`deprecated`）的规则。

## 二、 语义槽位契约字段（`frame_elements`）
* **`frame_elements`**：**结构化信息抽取的 Schema 契约**。与链接层 `allowed_fes` 形成一对一映射，规定了该场景下允许提取的全部语义角色。
* **`frame_elements[].name`**：**标准化槽位属性名**（如 `Source`、`Theme`、`Count`、`Target_resource`、`Error_reason`）。直接对应下游故障诊断数据库字段及链接层 `labels[].fe` 的取值范围。
* **`frame_elements[].definition`**：**槽位抽取说明**。在构建大模型 Prompt 或编写正则捕获组时，作为字段语义边界的解释文档，防止模型混淆相似槽位（例如区分 `Source` 仓库源与 `Target_resource` 具体失败资源）。
* **`frame_elements[].is_core` (`true`/`false`)**：**事件完整性判定与置信度权重**。
  * **`true`（核心槽位）**：构成该场景不可或缺的要素（如 `Download_failure` 必须明确 `Target_resource` 和 `Error_reason`）。若正则或模型未提取出核心槽位，系统可降低该条解析结果的置信度或触发二次补抓。
  * **`false`（外围/非核心槽位）**：补充修饰信息（如 `File_download` 中的 `Count` 数量），日志中未出现时不影响事件成立。

## 三、 双向路由与推理边字段
* **`lex_units` (`["download.v"]`)**：**正向词元索引数组**。与链接层文件的主键 `name` 严格对应，实现“场景 → 词元”的正向导航（与链接层 `bound_frames` 的“词元 → 场景”形成双向闭环）。
* **`relations`**：**跨场景知识图谱推理边**。定义当前场景与其他场景之间的时序或因果逻辑，支撑整份构建日志的根因分析（RCA）。
  * **`relation_type`**：语义关系类型（如 `Precedes` 时序先导、`Is Causative of` 因果驱动）。
  * **`target_frame`**：指向关联场景的 `frame_name` 外键。
  * **`note`**：推理逻辑业务注释，用于生成最终故障诊断报告中的根因解释链路。

## 四、 派生只读缓存与种子标记字段
* **`source_info_ids` (`["info_3709839d757f4966"]`)**：**派生只读缓存，非事实源**。唯一逐字事实源是 `instances/<source_info_id>.jsonl`；本字段由 `lu → instances` 聚合、**启动期重建**，写入侧禁止直接修改。仅供读侧使用：句柄渲染（`_collect_source_ids`）、`load_contents` 批量水合、U4 孤儿 GC 引用计数、U2 裂变阈值计算。缓存漂移由 `verify_integrity()` 兜底校正。
* **`is_seed`（独立持久化布尔，`source: "framenet_v17"`）**：**原生种子标记，禁止由 `source_info_ids` 派生**。若继续从指针派生，实例层落地后种子判定恒为 `False`，将同时击穿 D4 原生种子保护、GC_ROOT 永不回收、`delete_informations` 种子豁免三条机制。

---

### 链接层:
```
{
  "name": "download.v",
  "pos": "V",
  "definition": "从远程源获取文件、依赖包或构建产物的动作，涵盖正常下载流程与下载异常场景。",
  "bound_frames": [
    {
      "frame_name": "File_download",
      "allowed_fes": ["Source", "Theme", "Count"]
    },
    {
      "frame_name": "Download_failure",
      "allowed_fes": ["Target_resource", "Error_reason", "Source"]
    }
  ],
  "valences": [
    {
      "frame_name": "File_download",
      "total_annotated": 2,
      "fe_realizations": {
        "Source": [
          {
            "pattern": "from (?P<Source>\\S+)",
            "syntax_type": "PP[from]",
            "count": 1,
            "anno_ids": ["anno_001"]
          }
        ],
        "Theme": [
          {
            "pattern": "download (?P<Theme>\\w+),",
            "syntax_type": "NP_Obj",
            "count": 1,
            "anno_ids": ["anno_002"]
          }
        ],
        "Count": [
          {
            "pattern": "size: (?P<Count><NUM>|\\d+)",
            "syntax_type": "KV_Pair",
            "count": 1,
            "anno_ids": ["anno_002"]
          }
        ]
      }
    },
    {
      "frame_name": "Download_failure",
      "total_annotated": 1,
      "fe_realizations": {
        "Target_resource": [
          {
            "pattern": "download (?P<Target_resource>\\S+):",
            "syntax_type": "NP_Obj",
            "count": 1,
            "anno_ids": ["anno_003"]
          }
        ],
        "Error_reason": [
          {
            "pattern": ": (?P<Error_reason>.+)$",
            "syntax_type": "Colon_Clause",
            "count": 1,
            "anno_ids": ["anno_003"]
          }
        ]
      }
    }
  ],
  "annotations": [
    {
      "anno_id": "anno_001",
      "source_info_id": "info_3709839d757f4966",
      "frame_name": "File_download",
      "text": "Downloading from <URL>",
      "labels": [
        {"target": "Downloading", "lu": "download.v"},
        {"frame": "File_download", "fe": "Source", "span": "<URL>"}
      ]
    },
    {
      "anno_id": "anno_002",
      "source_info_id": "info_3709839d757f4966",
      "frame_name": "File_download",
      "text": "Start to download files, artifact list size: <NUM>",
      "labels": [
        {"target": "download", "lu": "download.v"},
        {"frame": "File_download", "fe": "Theme", "span": "files"},
        {"frame": "File_download", "fe": "Count", "span": "<NUM>"}
      ]
    },
    {
      "anno_id": "anno_003",
      "source_info_id": "info_998123aabbccdde0",
      "frame_name": "Download_failure",
      "text": "Failed to download <URL>: connection refused",
      "labels": [
        {"target": "download", "lu": "download.v"},
        {"frame": "Download_failure", "fe": "Target_resource", "span": "<URL>"},
        {"frame": "Download_failure", "fe": "Error_reason", "span": "connection refused"}
      ]
    }
  ]
}
```
#### 字段工程作用说明

## 1. 顶层元信息字段（Metadata）
* **`name` (`"download.v"`)**：**全局词元唯一主键与文件名索引**。用于倒排索引匹配（当日志出现该词根时快速定位本文件），同时作为跨文件引用的外键 ID。
* **`pos` (`"V"`)**：**词性消歧约束**。用于前置 NLP 流水线（如 spaCy/词性标注器）过滤同名异义词（区分动词 `download` 与名词 `download`），降低误触发率。
* **`definition` (`"从远程源获取..."`)**：**语义边界说明书**。在调用大模型（LLM）进行零样本/少样本语义抽取或歧义消解时，直接注入 System Prompt 作为判定该词元是否命中的语义依据。

## 2. 框架路由与约束字段（`bound_frames`）
* **`bound_frames`**：**多框架分发路由表**。解决单触发词对应多业务场景的问题，限定扫描到该词时只需加载列表内的候选框架，避免全库遍历。
* **`bound_frames[].frame_name`**：**目标框架外键**。指向 `frames/<frame_name>.json` 定义文件，建立词元层与框架本体层的关联。
* **`bound_frames[].allowed_fes`**：**合法槽位校验白名单（Schema Guardrail）**。用于后处理校验器（Validator）——无论正则还是大模型提取出结果，只要 `fe` 不在此列表中即判定为幻觉或提取越界并拦截。

## 3. 配价统计与规则特征索引（`valences`）
* **`valences`**：**按框架分组的特征提取引擎配置库**。将历史语料规律沉淀为可执行的匹配优先级与句法线索。
* **`valences[].frame_name`**：**配价所属框架命名空间**。确保不同框架下的同名槽位（如两个框架都有 `Source`）使用各自独立的匹配规则，互不干扰。
* **`valences[].total_annotated`**：**框架先验概率分母**。记录该词元在各框架下的历史总命中数，用于计算多框架冲突时的先验概率权重（例如 `File_download` 占 2/3，优先匹配）。
* **`valences[].fe_realizations`**：**按槽位聚合的倒排特征字典**。回答“如何从句子里抓出特定 `FE`”，支持针对单个缺失槽位进行定向正则补抓。
* **`fe_realizations.<FE>[].pattern`**：**可执行命名捕获组正则**。线上解析流水线的第一道防线（毫秒级提取），利用 `(?P<FE>...)` 语法实现匹配即结构化赋值，减少大模型算力消耗。
* **`fe_realizations.<FE>[].syntax_type`**：**句法结构分类标签**。不参与正则执行，主要用于规则聚合统计（防止重复添加同质正则）以及作为结构化线索提示大模型（如提示模型关注冒号从句或介词短语）。
* **`fe_realizations.<FE>[].count`**：**规则命中频次与调度权重**。用于引擎运行时的规则排序——优先执行高频 `pattern` 以提升整体吞吐量，同时辅助定期清理长期为 0 的僵尸规则。
* **`fe_realizations.<FE>[].anno_ids`**：**双向溯源证据指针数组**。建立“抽象规则”到“具体样本”的映射，便于规则调优时一键调取所有触发该正则的历史日志，或动态抽取 Few-Shot 示例。

## 4. 实例标注与语料证据池（`annotations`）
* **`annotations`**：**真值标注实例库（Ground Truth）**。既是 `valences` 统计的数据源，也是模型微调（SFT）与动态少样本检索（Dynamic Few-Shot）的语料池。
* **`annotations[].anno_id`**：**单条标注记录的局部唯一主键**。被上方 `valences` 中的 `anno_ids` 引用，也是构建跨日志行因果关系图谱（如 `anno_001` 导致 `anno_002`）的节点 ID。
* **`annotations[].source_info_id`**：**原始日志源外键**。指向原始日志文件/构建任务记录，实现从语义抽取结果到原始构建上下文的端到端溯源。
* **`annotations[].frame_name`**：**该日志句实际归属的事件框架**。标明在当前具体语境下，该词元最终激活的是哪一个候选框架。
* **`annotations[].text`**：**标准化日志模板文本**。保留脱敏/泛化占位符（如 `<URL>`、`<NUM>`）后的原句，用于文本相似度检索（RAG）与训练语料输入。
* **`annotations[].labels`**：**结构化语义角色序列**。将非结构化文本转化为机器可读的键值三元组，直接对应下游数据库入库字段或 NER/SRL 模型训练标签。
* **`labels[].target` & `labels[].lu`**：**触发词锚点对**。`target` 记录句中实际出现的词形变体（如 `Downloading`），`lu` 归一化映射回标准词元（`download.v`），解决时态与词形变化带来的匹配碎片化。
* **`labels[].frame` & `labels[].fe`**：**带命名空间的槽位标签**。显式声明该文本片段所属框架及语义角色，支持单句同时触发多框架槽位时的无歧义解析。
* **`labels[].span`**：**槽位抽取结果值**。记录从原句中切分出的具体参数或错误信息，是下游故障诊断规则引擎和根因分析（RCA）的直接输入变量。


#### 链接层定稿契约（跨层关联 · 双投影 · 三跳链路）

**三跳链路（`anno_id` 为全局 join key）**

```text
valences[].fe_realizations[].anno_ids
        │ ① 同文件指针（指向 annotations[].anno_id）
        ▼
annotations[].anno_id ──② source_info_id──▶ instances/<source_info_id>.jsonl
        ▲                                              │
        └────────── ③ anno_id 反向回指（实例行内必带） ───┘
```

* **① 正向指针**：`valences[].anno_ids` 只存指针，不复制数据副本。
* **② 文件级外键**：`annotations[].source_info_id` 直接等于实例层文件名；实例行内**不重复写** `source_info_id`。
* **③ 反向回指**：实例行内必须带 `anno_id`，否则链路单向（链接层可下钻到实例，实例回不到链接层）。**这是 v1 缺失的一环，v2 必须补齐。**

**双投影契约（同一批事实的两个投影，不是两份事实）**

| 维度 | 链接层 `annotations[]` | 实例层 `instances/*.jsonl` |
|:--|:--|:--|
| 分组键 | `lu` | `source_info_id`（文件名） |
| 文本形态 | **模板化**（`Downloading from <URL>`） | **逐字原文**（`Downloading from https://...`） |
| span 形态 | 占位符值（`<URL>` / `<NUM>`） | **字符偏移 `[start, end]`** |
| 用途 | 模式归纳 / Few-Shot 注入 / valence 聚合 | 溯源复核 / 闸门参数密度校验 / 回填 |
| 可重建 | ✅ 由实例层投影重建 | ❌ 唯一事实源 |

**三条不变量（缺失即漂移）**

| # | 不变量 | 缺失后果 |
|:--|:--|:--|
| **I1** | `instances/*.jsonl` 是**唯一逐字事实源**；`annotations[]` 是**派生投影**（带 `derived_from: "instances"`，可全量重建） | 两边各写一半，谁对谁错无法判定 |
| **I2** | 占位符（`<URL>`/`<NUM>`/`<*>`）**只允许出现在链接层投影**，严禁出现在实例层 | 闸门 `token not in evidence_text` 逐字比对 → 带占位符的参数全量误拒 |
| **I3** | `annotations[]` 只存**代表样本**（每 `(lu, frame_name)` 上限 `max_annotations_per_lu`，默认 20）；全集在实例层，`total_annotated` 记真实总数 | 高频 LU 文件无限膨胀，激活期读取拖慢路由（违背 `<1ms` 确定性匹配） |

**`LexUnitDefinition` 定稿字段（`lex_units/<lu>.json`）**

| 字段 | 类型 | 说明 |
|:--|:--|:--|
| `name` | `str` | 词元主键（含 `.v/.n/.a` 后缀），= 文件名，全局唯一 |
| `pos` | `str` | 词性消歧约束 |
| `definition` | `str` | 语义边界说明书（注入 LLM） |
| `bound_frames` | `List[BoundFrame]` | `frame_name` + `allowed_fes` 白名单，**非空** |
| `valences` | `List[Valence]` | `frame_name` + `total_annotated` + `fe_realizations`（`pattern` / `syntax_type` / `count` / `anno_ids`） |
| `annotations` | `List[LexAnnotation]` | **模板化代表样本**（`anno_id` / `source_info_id` / `frame_name` / `text` / `labels[]`），数量 ≤ `max_annotations_per_lu` |
| `derived_from` | `Literal["instances"]` | 投影来源声明；重建入口据此全量重算 |

> `count` / `total_annotated` 为**派生聚合值**，以实例层实时计算为准；落盘值仅作缓存，重建时必须由实例层覆盖。

**反向索引 `publish/anno_index.json`（必需，非可选）**

```json
{
  "anno_001": {"lu": "download.v", "source_info_id": "info_3709839d757f4966", "line_no": 12, "frame_name": "File_download"}
}
```

无此索引时，从 `anno_id` 定位实例需全表扫描所有 `.jsonl`，闸门每次参数密度校验退化为 `O(N)` 全库扫描。索引由写入侧维护，随发布快照原子切换。

**五条跨层完整性校验（并入 `verify_integrity()`）**

| # | 校验 | 失败含义 |
|:--|:--|:--|
| C1 | `valences[].anno_ids ⊆ annotations[].anno_id` | 价模式指向不存在的标注（断指针） |
| C2 | `annotations[].(lu=name, frame_name) ∈ bound_frames` | 标注挂到未绑定框架（越界） |
| C3 | `annotations[].anno_id` 在 `anno_index.json` 中可解析 | 投影与实例层失联（投影过期） |
| C4 | `instances[].(lu, frame_name) ∈ lex_units[lu].bound_frames` | 实例挂到未绑定框架（跨层串扰） |
| C5 | `text_raw[start:end] == span_text` | 偏移与文本不符（偏移漂移，闸门会静默放行错误参数） |

---

### 实例层

> **定稿口径（v2）**：本节 v1 示例（`status` 两态 + `labels[].span` 存值字符串 + `text` 为泛化模板）已过时，下方以 HTML 注释保留供追溯；生效契约为「形态三 · 逐字事实源」。

<!-- ========== 以下为 v1 过时示例（勿参考） ==========
> 形态一：阶段一初始落地态（status: "draft"）
```
{"anno_id": "inst_0001", "text": "Downloading from <*> <URL>", "freq": 220, "lu": null, "frame_name": null, "status": "draft", "labels": []}
{"anno_id": "inst_0002", "text": "Linking <*> shared library <*>", "freq": 67, "lu": null, "frame_name": null, "status": "draft", "labels": []}
{"anno_id": "inst_0003", "text": "patching file <*>", "freq": 447, "lu": null, "frame_name": null, "status": "draft", "labels": []}

```

> 形态二：阶段三回填完全体（status: "verified"）
```
{"anno_id": "inst_0001", "text": "Downloading from <*> <URL>", "freq": 220, "lu": "download.v", "frame_name": "File_download", "status": "verified", "labels": [{"target": "Downloading", "lu": "download.v"}, {"frame": "File_download", "fe": "Source", "span": "<URL>"}]}
{"anno_id": "inst_0002", "text": "Linking <*> shared library <*>", "freq": 67, "lu": "link.v", "frame_name": "Code_linking", "status": "verified", "labels": [{"target": "Linking", "lu": "link.v"}, {"frame": "Code_linking", "fe": "Artifact", "span": "<*>"}]}
{"anno_id": "inst_0003", "text": "patching file <*>", "freq": 447, "lu": "patch.v", "frame_name": "Code_patching", "status": "verified", "labels": [{"target": "patching", "lu": "patch.v"}, {"frame": "Code_patching", "fe": "Target_file", "span": "<*>"}]}

```
========== v1 过时示例结束 ========== -->

#### 实例层定稿契约（v2 · 逐字事实源 · 字符偏移）

> 形态三：定稿落地态（一行一条标注实例；`source_info_id` 由文件名派生，行内不重复写）

```json
{"anno_id": "anno_001", "lu": "download.v", "frame_name": "File_download", "bind_status": "Verified", "text_raw": "Downloading from https://registry.npmjs.org/pkg.tar.gz", "line_no": 12, "template_id": "tpl_0001", "freq": 220, "weight": 1.0, "target": {"lu": "download.v", "span_text": "Downloading", "start": 0, "end": 11}, "labels": [{"fe": "Source", "span_text": "https://registry.npmjs.org/pkg.tar.gz", "start": 20, "end": 56}]}
{"anno_id": "anno_002", "lu": "download.v", "frame_name": "File_download", "bind_status": "Verified", "text_raw": "Start to download files, artifact list size: 37", "line_no": 31, "template_id": "tpl_0002", "freq": 67, "weight": 1.0, "target": {"lu": "download.v", "span_text": "download", "start": 14, "end": 22}, "labels": [{"fe": "Theme", "span_text": "files", "start": 23, "end": 28}, {"fe": "Count", "span_text": "37", "start": 54, "end": 56}]}
{"anno_id": "anno_003", "lu": "download.v", "frame_name": "Download_failure", "bind_status": "Verified", "text_raw": "Failed to download https://cdn.example.com/a.tgz: connection refused", "line_no": 88, "template_id": "tpl_0003", "freq": 5, "weight": 1.0, "target": {"lu": "download.v", "span_text": "download", "start": 13, "end": 21}, "labels": [{"fe": "Target_resource", "span_text": "https://cdn.example.com/a.tgz", "start": 22, "end": 52}, {"fe": "Error_reason", "span_text": "connection refused", "start": 54, "end": 72}]}
```

**`InstanceRecord` 定稿字段（`instances/<source_info_id>.jsonl`，一行一条）**

| 字段 | 类型 | 说明 |
|:--|:--|:--|
| `anno_id` | `str` | **全局 join key**；被链接层 `valences[].anno_ids` 与 `annotations[].anno_id` 双向引用 |
| `lu` | `str \| null` | 链接层词元外键；`bind_status=Created` 时为 `null` |
| `frame_name` | `str \| null` | 场景层框架外键；必须 ∈ `lex_units[lu].bound_frames`（校验 C4） |
| `bind_status` | 四态枚举 | `Created → In_Progress → Finished_Initial → Verified`。**与场景层 `status`（draft/verified）不同名、不共用**，避免污染护栏误读 |
| `text_raw` | `str` | **逐字原文行**（严禁含 `<URL>`/`<NUM>`/`<*>` 占位符，见 I2）。闸门逐字复核的唯一依据 |
| `line_no` | `int` | 原始切片行号锚点；与文件名 `source_info_id` 共同构成精确证据句柄 |
| `template_id` | `str \| null` | 上游 Drain3 模板 ID，仅用于回溯模板聚合，不参与闸门判定 |
| `freq` | `int` | **模板聚合频次**（该模板在源批次内出现次数），作用于本条代表行，**不是本条出现次数** |
| `weight` | `float` | **排序权重**（来自 `DistilledUnit.weight`；doc 源为位置权重 50/25/15/4）。**严禁与 `freq` 混用**——把标题权重当出现次数写库会污染抽样与统计 |
| `target` | `SpanLabel` | 触发词跨度（`lu` + `span_text` + `start`/`end`），支持分离式短语词元（`roll ... back`） |
| `labels` | `List[SpanLabel]` | FE 层跨度（`fe` + `span_text` + `start`/`end`），逐字原文 + 精确字符偏移 |

> **文件级约束**：文件名 = `source_info_id`（外键），行内不重复写该字段；`.jsonl` 支持流式逐行读取与原子级状态回填。
> **预留未启用**：NI 三枚举（`CNI`/`DNI`/`INI`）与 GF/PT 句法层（见 §4.1 四）在 v2 **不落盘**，字段位置保留。

<!-- ========== 以下为 v1 字段说明（已过时，由上方定稿契约取代） ==========
#### 实例层（instances/<source_info_id>.jsonl）字段工程作用说明
```
## 0. 文件级自标识与结构约束（File-Level Identity）
* **文件名自标识（`<source_info_id>.jsonl`，如 `info_3709839d757f4966.jsonl`）**：**批次/语料源全局唯一自标识**。直接复用文件名称作为该批次清洗语料的唯一外键（不再在文件内每行重复冗余写入 `source_info_id` 字段），与场景层 `frames/<frame_name>.json` 的 `source_info_ids` 数组形成双向溯源闭环。
* **文件物理形态（JSON Lines）**：单份 `.jsonl` 文件代表一个完整的清洗语料批次集合，内部包含多个独立的 `anno_id` 记录（每行一个合法的紧凑 JSON 对象），支持流式逐行读取（Zero-Memory-Overhead）与原子级状态回填。

## 1. 核心标识与语料载体字段（单行记录内）
* **`anno_id` (`"inst_0001"`)**：**实例层原子记录全局唯一主键**。在同一份 `<source_info_id>.jsonl` 内每行拥有独立的 `anno_id`，用于被链接层（`lex_units/<lu>.json`）中 `valences` 的 `anno_ids` 数组反向引用，建立“抽象正则特征”到“具体清洗语料”的双向指针。
* **`text` (`"Downloading from <*> <URL>"`)**：**标准化清洗语料文本（对齐 FrameNet 原生 `<text>` 规范）**。存储经过降噪、变量泛化后的高纯度日志信息单元，作为链接层正则匹配、AI 自主语义建模及下游 RAG 检索的直接文本载体（也可按团队规范命名为 `information`）。
* **`freq` (`220`)**：**批次内聚合出现频次**。记录该清洗模板在当前原始语料源中的累计出现次数，用于评估事件重要程度（区分高频主干流程与低频长尾异常），并作为自动化建模阶段的样本抽样权重。

## 2. 跨层咬合外键字段
* **`lu` (`"download.v"` / `null`)**：**链接层词元外键**。阶段一（`status: "draft"`）落盘时为 `null`；在阶段三回填匹配到触发词后填入标准词元主键，指向 `lex_units/<lu>.json`。
* **`frame_name` (`"File_download"` / `null`)**：**场景层框架外键**。阶段一（`status: "draft"`）落盘时为 `null`；在阶段三回填完成场景路由后填入标准框架名，指向 `frames/<frame_name>.json`，支撑下游知识图谱构建与根因推理。

## 3. 全自动状态机与结构化抽取结果字段
* **`status` (`"draft"` / `"verified"`)**：**全自动流水线生命周期状态机**。
  * **`"draft"`（阶段一初始落地态）**：表示刚完成模板清洗与聚类、尚未完成语义绑定的草稿状态，作为阶段二 AI 全自动语义建模的输入样本池与阶段三回填脚本的待处理队列标记。
  * **`"verified"`（阶段三回填完全体）**：表示已完成场景路由、槽位抽取及 Schema 校验的正式归档状态，供下游 AI 诊断与推理引擎直接消费。
* **`labels`**：**语义角色切分结果序列（与链接层 `annotations[].labels` 结构 100% 同构）**。阶段一为空数组 `[]`；阶段三回填后填入 `target`/`lu` 触发词锚点及带 `frame` 命名空间的 `fe`/`span` 槽位键值对，直接作为结构化故障诊断特征与模型微调（SFT）标签。

```
========== v1 字段说明结束 ========== -->
---

### 四阶段演进流程
```
【阶段〇：投料去噪（不入库）】
原始投料（ANSI 转义 / 时间戳前缀 / Markdown 围栏 / 表格噪声）
  ──(仅删除式去噪 + 空白归一)──> 清洗后语料
  ⚠️ 原始投料**不归档**：仅记录 `source` URI + `raw_sha256` 指纹，保留"清洗是否失真"的事后审计能力

【阶段一：自底向上清洗（冷启动）】
清洗后语料 ──> 按批落盘【实例层 instances/<source_info_id>.jsonl】
                （source_info_id = sha256(清洗后语料批次)，同批恒同主键；批头元数据记 distiller_version + clean_rules_hash）
          ├──(逐行/逐句切分 + span 定位)──> 文件一【事实语料 DistilledUnit】
          │                              └──> 逐行转 InstanceRecord（bind_status: "Created"）写入同一批文件
          └──(词元挖掘)──> 文件二【候选词元表 CandidateLU】
                            └──> 仅作阶段二提示词素材：不落盘、不进库、不作证据、可由 DistilledUnit 确定性重算

【阶段二：AI 语义建模】
AI Agent 读入两条通道，分工不同：
  ├─ 文件二（候选 LU 清单）──> 回答"该建哪些 lu、路由到哪些候选框架"
  └─ 实例层 draft 逐字行 ──> 回答"证据是什么"
  ──> 产出【场景层 frames/*.json】+【链接层 lex_units/*.json（bound_frames / valences / 模板化 annotations）】
  ──> JSON Schema 校验门禁（LU 白名单 / allowed_fes 越界即判幻觉拦截）
  ⚠️ AI 禁止直接写 instances/、publish/anno_index.json、frames.source_info_ids —— 三者只接受投影重建

【阶段三：自动化语义回填（Backfill）】
加载校验通过的 frames & lex_units ──> 按 source_info_id + line_no + span 在 instances/ 内水合逐字行（文件自足，无外部证据层依赖）
  ──> 填充 lu / frame_name / target / labels ──> bind_status: Created → In_Progress → Finished_Initial
  ──> 投影重建：frames.source_info_ids（实例聚合）+ lex_units.annotations（模板化代表样本，每 (lu, frame) ≤ 20）+ publish/anno_index.json
  ──> 闸门双校验（参数密度 + 跨框架收敛）通过后才翻转为 Verified

【阶段四：稳态增量运行】
新清洗语料进入 ──> 命中规则先落 draft（不得跳过闸门直接 verified）
  ──> 闸门校验后翻转 Verified
  ──> 未命中 draft 累积到阈值 ──> 触发阶段二重新建模 ──> 触发投影重建

```
> **⚠️ v2 修订（阶段三/四）**：① 状态字段改名为 `bind_status`，四态 `Created → In_Progress → Finished_Initial → Verified`，与场景层 `status` **不共用**；② **命中规则不得跳过闸门**直接输出 `Verified`——规则命中结果一律先落 `draft`，经闸门双校验（参数密度 + 跨框架收敛）后才可翻转 `Verified`；否则二阶自指约束会从后门失效。
>
> **⚠️ v2 修订（阶段〇/一/二）**：③ **归档对象是「清洗后语料」，不是投料本身**——投料含大量噪音，入库只保留去噪产物，`source_info_id = sha256(清洗后语料批次)` 且**即实例文件名**；原始投料仅留 `source` + `raw_sha256` 指纹，既不存噪音又不丢失失真审计能力。
> ④ **「清洗」必须区分两类操作，否则自相矛盾**：*删除式去噪*（剥离 ANSI / 时间戳 / 围栏 / 表格噪声，产物仍是逐字原文的子集）唯一落点是实例层 `text_raw`；*替换式泛化*（`<NUM>` / `<URL>` / `<*>`）**只能进链接层投影**，进实例层即违反 I2。日志源的 Drain3 模板（带 `<*>`）因此只能作 `LexAnnotation.text`，实例层必须落"每条真实日志行去噪后的逐字形态"。
> ⑤ **lu候选不落盘**：`CandidateLU` 是纯提示词素材，可由 `DistilledUnit` 确定性重算（同批 units 必得同份 candidates），因此不进任何归档目录、不参与任何校验输入。
> ⑥ **两条通道分工不可互换**：事实语料决定"证据是什么"（固化进 `instances/` 唯一事实源）；lu候选只决定"要建哪些 lu 文件、路由到哪些候选框架"（调度清单，用后即弃）。链接层 `derived_from="instances"`，**不接受由 lu候选 直接生成的证据**，否则 C1/C3 立即报违规。
> ⑦ **阶段一写入入口（唯一合法路径）**：`FrameVaultStorage.land_distilled_instances(source_info_id, body, units)` ➔ 内部走 `instance_ingest.hydrate_verbatim_lines()`，用 `DistilledUnit.line_no` 回到 `body`（清洗后语料正文）取逐字行，`weight` / `freq` 逐行取自指向该行的单元；`anno_id = sha256(source_info_id + line_no + text_raw)[:16]`，因此**同批重跑恒得同主键、`merge=True` 增量落盘幂等**。只有"已有清洗后逐字行、无蒸馏单元"的场景才用 `land_draft_instances(source_info_id, lines)` 直接落盘。

---

### 异构原始数据源处理
```
【异构原始数据源】
  ├── 1. 运行/构建日志 (.log, .out)
  │     ├── Stage 1 (LogDistillHandler): Drain3 模板聚类 + 频次统计 ──▶ 泛化模板 (freq=220)
  │     └── Stage 2 (LogLUMiner): 频次加权 + 依存句法提取 ──▶ candidate_lus
  │
  ├── 2. 技术文档 / SOP / Issue (.md, .rst, .txt)
  │     ├── Stage 1 (DocSentenceDistiller): 剔除代码块/表格噪声 + 按标题/因果句切分为单句 + 位置赋权
  │     └── Stage 2 (DocLUMiner): 标题动作词 + 条件/异常句谓词提取 ──▶ candidate_lus
  │
  ├── 3. 源代码与构建脚本 (.py, .sh, .go, .java)
  │     ├── Stage 1 (CodeEventDistiller): AST/正则提取异常类、函数签名、logger/raise 字符串字面量
  │     └── Stage 2 (CodeLUMiner): 异常名转事件名词 + 动词前缀/日志字面量句法分析 ──▶ candidate_lus
  │
  └── 4. 结构化配置与错误码表 (.json, .yaml, .csv)
        ├── Stage 1 (ConfigEventDistiller): 扁平化提取 code / error / description 键值对
        └── Stage 2 (ConfigLUMiner): 错误码直接映射为 Event_Noun + 描述句提取 ──▶ candidate_lus
                                                                           │
                                                                           ▼
                                                        统一合并输出：candidate_lus.json

```
---

## 0. 认知备忘（Why）

### 0.1 为什么用框架语义学替代现有知识结构：五条理由逐条判定

| # | 理由 | 判定 | 依据 / 工程落地约束 |
|:--|:--|:--|:--|
| ① | 天然的场景内聚与鲜明特征 | **成立，但代码域是多对多** | 一个函数常同时参与多个流程，不能「一页一框架」。采用 **Perspective 框架**（交易场景中 `Commerce_buy` / `Commerce_sell` 各自通过 `Perspective on` 挂接中性场景枢纽 `Commerce_scenario`）。 |
| ② | 最小的场景完备性 | **半成立，且有层级边界** | FE 集是「够**识别**场景」，不是「够**填**字段」。核心 FE（`is_core=True`）定义场景唯一性；外围 FE（`is_core=False`，如时间/手段）按需补充。最小性在**场景层**成立。 |
| ③ | 可生长的场景关联（框架间关系） | **最强，且是决定性优势** | 相对现行 `3 生命周期 × 4 粒度` 网格：**加维度=重建**（所有路径失效）；**加边=追加**（只影响局部）。关系边内聚于起点框架 JSON，是自迭代系统唯一能承受的生长方式。 |
| ④ | 结构性基本正确的语义压缩 | **成立，但方向必须改** | `instances/<source_info_id>.jsonl` 中的逐字事实是**证据**，不可压。可压的是「哪一页在说什么」➔ `Frame + Core FEs` 静态前缀，压缩比约 **8–100 : 1**。 |
| ⑤ | 统一的激活方式 | **成立，且是闭环的必要条件** | 写（构建对齐）与读（运行期激活）共用同一套「标识符拆分 ➔ 别名映射 ➔ 双轨归一化（LU 词形 + 中文子串/Bigram）➔ 向量兜底」管道。 |

**一句话边界**：框架层压缩的是**索引**，不是**证据**。证据必须留指针（`source_info_id` + 行号/偏移锚点），否则 R5 中「501 次事后折叠 → 取证丢失 → 重读」的循环会原样重演。

### 0.2 「双轨」的准确含义：单一事实源，两个投影

R5 的三处真实 bug（R4 分隔符漂移、R5 熔断语义漂移、R6 别名腰斩预算）证明**同一事实存在两套维护约定必然导致漂移**。因此双轨严格定义为：

```text
单一事实源（逐字标注事实 = instances/<source_info_id>.jsonl）
        ├──► 场景层投影 frames/<FrameName>.json（Definition + FE + lex_units + 派生 source_info_ids）
        ├──► 链接层投影 lex_units/<lu>.json（bound_frames + valences + 模板化 annotations）
        ├──► 人向投影（离线导出原生 FrameNet XML / 网页渲染视图 / 拓扑检查报告）
        └──► 机器向投影（派生 frame_index.json + lu_index + anno_index + L0/L1 静态认知前缀）
```

> **v2 修订**：v1 曾把 `frames/<FrameName>.json` 与 `information/<info_id>.md` 并列声明为「单一事实源」，导致标注事实存在两个可写落点。v2 将**逐字标注事实的唯一事实源收敛至实例层**，框架层与链接层降级为投影（框架层 `source_info_ids` 为派生只读缓存）。

### 0.3 三层信息粒度：证据 / 槽位 / 叙述

| 层 | 物理载体 | 性质 | 可否压缩 |
|:--|:--|:--|:--|
| **L2 证据（Evidence）** | `instances/<source_info_id>.jsonl`（清洗后语料逐字行 + 字符偏移） | 不可归一化，带确定性行号/偏移锚点 | **不可压**，运行期惰性水合 |
| **L1 槽位（Frame & FE）** | `frames/<FrameName>.json`（`Core/Peripheral FE` + `LU` + `Relations`） | 类型化、归一化、带 `source_info_ids` 指针 | 可压至 8–100 : 1（编译为静态前缀） |
| **L0 全局骨架（Skeleton）** | 运行期固定系统模板前缀 | 字节级稳定，跨棒/跨会话 100% 共享 | **唯一参与 KV Cache 共享的前缀层** |

> **v2 三层归档补充**：标注事实（逐字原文 + 字符偏移）的物理载体由框架 JSON 的 `source_info_ids` 迁移至 `instances/<source_info_id>.jsonl`；框架层仅保留**派生只读句柄**，链接层保留**模板化代表样本**。三者关系见「schema设计 · 链接层定稿契约」。
>
> **v2 修订（L2 载体迁移）**：`information/` 不再是 L2 证据的载体。**投料本身含大量噪音**（ANSI 转义 / 时间戳前缀 / Markdown 围栏 / 表格噪声），且日志类语料的「文本体量」与「实际消费速度」严重背离——实践中从未发生对原始投料的回溯，维护它的成本纯属沉没。因此：
> ① **只归档清洗后语料**：`instances/<source_info_id>.jsonl` 即唯一逐字事实源，`source_info_id` 就是该文件名，`source_info_ids` 因此指向清洗后实例；
> ② **原始投料不落盘**：仅保留 `source` + `raw_sha256` 指纹，既不存噪音又不丢失「清洗是否失真」的事后审计能力；
> ③ **运行期记忆不受影响**：`memory/` 会话池使用独立 `runtime_root/notes/`，与知识底座物理隔离。

---

## 1. 现状实测与核心收敛决策（解决 v0.4 §9 全部待决问题）

### 1.1 现状召回病灶
现行 `local_markdown_storage.py` 存在 **无 IDF（高频词主导）、长文档天然占优（分母固定）、无同义/词形归一化** 三大缺陷，导致 R5 实测中 `read_file` **786 次 / 234 唯一路径（冗余 70.2%）**、前缀命中率仅 **58.7%**。替换召回内核为「框架激活 + 按需水合」比工具层加缓存更上游。

### 1.2 里程碑 1 五项核心锁定裁决（彻底关闭 v0.4 Q1–Q5）

| 原待决项 | 里程碑 1 最终裁决 | 工程落地形式 |
|:--|:--|:--|
| **Q1. 双轨主从归属** | **`frames/<FrameName>.json` 为唯一事实源（SSOT）**；原生 XML 与全局索引均为单向派生投影。 | 废除平行双库维护，消除同步漂移。 |
| **Q2. 首期框架规模** | 按需渐进生长，不设死板硬编码上限，通过《FrameNet II》第 2 章合并铁线与过载裂变阈值（单框 `>= 15` 切片触发裂变）控制粒度。 | 首期从本仓核心流程与 NLTK 懒加载种子起手（约 20–40 帧）。 |
| **Q3. 全局注册表形态** | 彻底废除外部测试 Markdown 表格（`frame_index.md`），改为**自动派生的机器可读 `frame_index.json`**。 | `FrameVaultStorage` 每次写提交后原子刷新，丢失可全量自愈重建。 |
| **Q4. 关系存储形态** | **去单点关系文件**：驳回单一 `frame_relation.json`，将有向出边直接内聚进起点框架 `<FrameName>.json`；加载时秒级构建内存双向邻接表。 | 多任务并发写入不同框架零冲突，删除框架即原子清理其出边。 |
| **Q5. 标识绑定铁律** | **文件名与 `frame_name` 100% 严格一致**：`frames/<FrameName>.json`（遵循原生首字母大写蛇形风格 `^[A-Z][a-zA-Z0-9_]*$`）。 | 一条正则断言绑定文件与主键，彻底消灭三处命名不一致。 |

---

## 2. 物理归档形态与核心数据契约（Schemas）

### 2.1 归档目录布局（Vault Layout）

> **⚠️ 已过时（v1 两层布局）**：权威布局见文首「schema设计 · 三层架构目录」（`frames/` + `lex_units/` + `instances/` + `publish/`）。**`information/` 已退役**（投料噪音不入库、运行期记忆走独立 `runtime_root/notes/`），L2 证据载体统一为 `instances/<source_info_id>.jsonl`。本节内容保留供追溯，**勿据此实现**。

<!-- ========== v1 两层布局说明（过时） ==========
存储根目录 `<vault_root>/` 仅保留两个平级核心目录与两个轻量辅助文件，彻底删除旧版 `labeling/`、`relating/`、`ontology/` 及 `debug/release/gold` 三层子目录：

```text
<vault_root>/
├── frame_index.json                      # 【全局框架注册表】自动派生维护，用于新建期防重对齐与秒级目录检索
├── alias_map.json                        # 【可选】领域硬缩写/同义词映射表（如 {"k8s": "kubernetes", "重构": "refactor"}）
├── .trash/                               # 【安全回收站】删除阶段的软删除隔离区（按时间戳归档）
├── information/                          # 【L2 离散原文事实层】保留
│   ├── info_8f9a2c1b4d0e7712.md          # 带 YAML Frontmatter（source URI/行号）+ 原始代码/文本切片
│   └── info_3c11e90a7b2f4481.md
└── frames/                               # 【L1 认知框架层】SSOT，内聚 Definition + FE + LU + Outgoing Relations
    ├── Intentionally_create.json         # 按需从 nltk.corpus.framenet 懒加载物化的原生种子框架
    ├── Translating.json                  # 按需从 nltk.corpus.framenet 懒加载物化的原生种子框架
    └── Code_refactoring.json             # 领域增量抽取的框架（与原生结构 100% 同构）
```
========== v1 两层布局说明结束 ========== -->

### 2.2 `frames/<FrameName>.json` 标准结构示例

```json
{
  "frame_name": "Code_refactoring",
  "definition": "在保持外部行为语义不变的前提下，对代码内部结构进行等价转换。",
  "is_lexical": true,
  "status": "verified",
  "frame_elements": [
    { "name": "Cognizer", "definition": "执行转换或重构的主体", "is_core": true },
    { "name": "Source_representation", "definition": "待重构的原始代码切片", "is_core": true },
    { "name": "Target_representation", "definition": "重构后的目标代码结构", "is_core": true },
    { "name": "Means", "definition": "重构遵循的设计模式或静态分析规则", "is_core": false }
  ],
  "lex_units": ["refactor.v", "restructure.v", "refactoring.n", "重构", "结构等价转换"],
  "relations": [
    {
      "relation_type": "Inherits from",
      "target_frame": "Translating",
      "note": "代码重构本质上是保持语义不变的结构等价转换"
    },
    {
      "relation_type": "Uses",
      "target_frame": "Code_testing",
      "note": "依赖测试用例验证行为等价性"
    }
  ],
  "source_info_ids": ["info_8f9a2c1b4d0e7712"]
}
```

### 2.3 8 种标准主动正向框架关系枚举（`FrameRelationType`）

直接复用 FrameNet v17 原生框架间关系，**仅在起点框架 JSON 中存储主动正向关系，反向镜像关系由存储层加载时在内存中自动推导**：

| 主动正向枚举值（入库存储） | 原生反向镜像标签（内存推导，不存盘） | 语义定义 | 运行期前缀扩散策略 |
|:--|:--|:--|:--|
| **`Inherits from`** | `Is Inherited by` | 子框架是父框架的精确特化（Is-A），继承父框架所有核心槽位约束。 | **强扩散**（向上带出父框架定义与核心 FE） |
| **`Uses`** | `Is Used by` | 当前框架在语义或执行上预设、依赖目标背景框架（Presupposes）。 | **强扩散**（带出前置依赖背景） |
| **`Subframe of`** | `Has Subframe(s)` | 当前框架是复杂宏观事件流中的一个子阶段。 | **中扩散**（向上带出宏观流程全景） |
| **`Precedes`** | `Is Preceded by` | 在同一宏观流程下，当前框架在时间或逻辑上先于目标框架发生。 | **时序扩散**（提示下一步预期动作） |
| **`Perspective on`** | `Is Perspectivized in` | 当前框架是从特定参与者视角对中性背景框架的刻画。 | **强扩散**（对齐中性背景场景） |
| **`Is Causative of`** | *(无对称反向标签)* | 当前框架的动作直接导致目标状态或事件框架的发生。 | **因果扩散**（提示动作产生的后置状态） |
| **`Is Inchoative of`** | *(无对称反向标签)* | 当前框架描述进入目标稳定状态框架的起始变化过程。 | **状态扩散**（关联目标稳态约束） |
| **`See also`** | *(对称弱关联)* | 两个框架因激活词重叠易混淆，需对比区分边界（**无语义继承**）。 | **仅在拓扑详情展示（严禁参与自动扩散）** |

---

## 3. `nltk` 与 `nltk_data` 的集成边界

采用**“最小化按需依赖（Minified Dependency）”**策略，严禁全量拉取 3GB 仓库：

| 职责维度 | 承担的具体职责 | 不负责的架构红线 |
|:--|:--|:--|
| **离线/构建期** | 1. 直接通过 `nltk.corpus.framenet.frame_by_name()` 按需懒加载原生框架定义、FE、LU 与关系作为种子。<br>2. 在 `export_framenet_xml.py` 导出时，用 `FrameNetCorpusReader` 做往返解析断言校验。 | **不解析任何外部测试 Markdown 表格**；不反向修改 `nltk_data` 源文件；不用 NLTK 做代码切片或领域概念抽取。 |
| **运行期** | 仅安装精简 `wordnet` + `omw-1.4`（~10MB），调用 `nltk.stem.WordNetLemmatizer` 对英文查询词与 `lex_units` 做形态学词形还原（Zero-I/O）。 | **不参与运行期主存储与图检索**（运行期只读 `frames/*.json`）；**不负责中文分词**；**不负责向量相似度计算**。 |

---

## 4. 知识底座全生命周期规范（CRUDQ 完整契约）

### 4.1 构建阶段 — 新建（Creation Phase · `organization/plugins/frame_extractor.py`）

#### 一、 《FrameNet II》第 2 章框架拆分与合并准则
* **必须拆分（Split）的 4 条红线（满足任一条即拆为独立 Frame）**：
  1. *核心槽位数量与类型不同（Sec 2.1.1）*：如“服务自发降级（Inchoative，无外部触发者）”与“网关主动触发熔断（Causative，含 `Agent/Cause`）”必须拆为 `Service_degradation` 与 `Trigger_circuit_breaker`，并用 `Is Causative of` 连接。
  2. *体貌与阶段结果蕴含不同（Sec 2.1.2）*：只表示“排查过程（`Investigating`）”与蕴含“修复达成（`Resolve_problem`）”必须拆开，并用 `Precedes` 连接。
  3. *参与者视角与侧重点不同（Sec 2.1.3）*：同一交互场景的发起方（`Request_sending`）与处理方（`Request_handling`）必须拆开，各自通过 `Perspective on` 挂接中性非词汇枢纽 `Rpc_exchange_scenario`（`is_lexical=False`）。
  4. *背景预设与前置条件不同（Sec 2.1.4.2）*：强依赖鉴权前置的操作与匿名公开操作必须拆分。
* **严禁拆分（Lump / Merge）的 3 条铁线（防止框架爆炸）**：
  1. *纯语法、词性与语态差异（Sec 2.2.1）*：`refactor.v`、`refactoring.n`、`refactored` 与中文 `重构`、`结构调整` **必须合并在同一个 `Code_refactoring.json` 中**。
  2. *标量或正反义两极（Sec 2.2.2）*：`high_latency` 与 `low_latency`、`cache_hit` 与 `cache_miss` 共享相同核心 FE，必须合并在同一标量状态框架中。
  3. *纯语域、方言或同义缩写（Sec 2.2.3）*：口语/书面语差异与缩写（`k8s` / `kubernetes`）归入同一框架的 `lex_units` 或 `alias_map.json`。

#### 二、 三类新建路径与字段必填/缺省契约
1. **基于 FrameNet 复用新建（Inherit & Extend）**：新建领域子框架（如 `Code_refactoring`）时，**必须同时填充指向父框架的 `Inherits from` 或 `Uses` 边**，校验父框架所有 `Core FE` 在子框架中有对应槽位映射（手册 Sec 6.1.1）；若父框架尚未物化，存储层直接调用 `nltk.corpus.framenet.frame_by_name()` 懒加载生成 `frames/<ParentFrame>.json`（`source_info_ids=["seed:framenet_v17"]`）。
2. **领域全新框架生成（Create Root）**：本地注册表与原生 `framenet_v17` 均无合适父节点时从零生成；独立根框架允许 `relations=[]`。
3. **宽泛框架裂变细化（Splitting）**：派生细粒度子框架时，必须在新建时建立 `Inherits from` 或 `Subframe of` 边指向原宽泛框架。

| 字段名 | 约束级别 | 填充要求与默认值 |
|:--|:--|:--|
| `frame_name` | **必填** | 正则 `^[A-Z][a-zA-Z0-9_]*\$`，严格首字母大写驼峰下划线。 |
| `definition` | **必填** | 1~2 句话明确描述场景参与者与状态流转。 |
| `is_lexical` | **可缺省（默认 `True`）** | 可唤醒框架为 `True`；非词汇背景枢纽（如 `*_scenario`）设为 `False`（手册 Sec 6.2.2.1）。 |
| `status` | **可缺省（默认 `"verified"`）** | 离线脚本/人工录入默认 `"verified"`；AI 后台异步沉淀默认 `"draft"`。 |
| `frame_elements` | **必填** | **至少包含 1 个 `is_core=True` 核心元素**；`is_core=False` 外围元素**可缺省（默认 `[]`）**。 |
| `lex_units` | **条件必填** | `is_lexical=True` 时**至少 2 个有效激活词**（保留 `.v/.n/.a/.prep` 后缀并混排中文触发词）；`is_lexical=False` 时**可缺省为 `[]`**。 |
| `relations` | **条件必填 / 可缺省** | 复用/继承/裂变新建时**必须填充**父指向边（禁自环）；独立根框架**可缺省（`[]`）**；`note` **可缺省（`None`）**。 |
| `source_info_ids` | **必填** | 自动注入当前切片 `info_id`（NLTK 种子固定填 `["seed:framenet_v17"]`）。 |

#### 三、词汇框架与非词汇框架

> 根据框架是否能够被自然语言中的具体词汇直接激活，框架在元信息（Framal Type）上主要分为**词汇框架（Lexical frames）**和**非词汇框架（Non-lexical frames）**。

##### 1. 激活词（Lexical Units, LUs）
* **词汇框架（Lexical）：** **有激活词**。每个词汇框架下都至少挂载着一个或多个具有相同语义背景的词元（例如动词、名词、形容词等）。当这些词在句子中出现时，就会直接触发该框架。
* **非词汇框架（Non-lexical）：** **无激活词**。其词元列表为空，自然语言中不存在能够直接触发该框架的单个词汇。

##### 2. 语料标注集（Annotation Sets）
* **词汇框架（Lexical）：** **有标注集**。
* **非词汇框架（Non-lexical）：** **无标注集**。因为没有激活词，所以它不对应任何具体的语料库句子，仅作为纯粹的语义概念节点存在。

##### 3. 主要功能（Primary Function）
* **词汇框架（Lexical）：** 负责**刻画具体的语义场景**。用于描述通过具体词汇所表达的事件、状态或关系。
* **非词汇框架（Non-lexical）：** 负责**连接框架关系与充当抽象节点**。它们存在的目的是在语义网络中连接两个或多个其他框架，常作为继承关系（Inheritance）的上位抽象节点、视角关系（Perspective on）的宏观背景，或复杂事件序列的统筹场景（Scenario），以保持整个框架层级结构的逻辑连贯性。

##### 4. 典型例子（Typical Examples）
* **词汇框架（Lexical）：**
  * `Commerce_buy`（买）：包含激活词 *buy.v*、*purchase.v*、*purchase.n* 等。
  * `Giving`（给予）：包含激活词 *give.v*、*donate.v*、*gift.n* 等。
* **非词汇框架（Non-lexical）：**
  * `Commercial_transaction`（商业交易）：作为宏观背景，统筹“买（`Commerce_buy`）”和“卖（`Commerce_sell`）”等具体视角，但本身没有激活词。
  * `Reciprocality`（交互性）：作为高阶意象图式节点，连接所有具有对称或交互性质的框架（如聊天、交易等）。

##### 5. 核心对比速览表

| 对比维度 | 词汇框架 (`Lexical`) | 非词汇框架 (`Non-lexical`) |
| :--- | :--- | :--- |
| **激活词 (LUs)** | **有**（至少包含 1 个词元） | **无**（词元列表为空） |
| **语料标注集** | **有**（包含真实的句子标注） | **无**（纯抽象概念，无例句） |
| **主要功能** | 刻画具体词汇触发的语义场景 | 连接框架关系、充当上位抽象节点或背景场景 |
| **典型例子** | `Commerce_buy`（买）、`Giving`（给予） | `Commercial_transaction`（商业交易场景） |

##### 6. 非词汇框架（Non-lexical frames）
> 核心作用与特征解释

* **纯概念连接作用** 非词汇框架本身不与任何具体词汇关联，也没有对应的语料库例句标注集（Annotation sets）。它们存在的唯一目的是在语义网络中连接两个或多个其他框架，维持整个框架层级结构的完整性和逻辑连贯性。

* **充当上位抽象节点** 在框架间关系（如继承关系 Inheritance 或视角关系 Perspective on）中，非词汇框架通常处于更抽象的上位位置。具体的词汇化框架（Lexical frames）会向下继承它们的框架元素（FEs），或者作为观察该抽象场景的特定视角。

* **常见类型与典型示例**
>实践中，非词汇框架主要体现在以下几种场景中

1. 复合场景框架（Scenario frames）。 用于统筹一整个复杂事件序列或宏观域的抽象背景，其名称往往带有 Scenario 后缀。例如：Commercial_transaction（商业交易）或 Employment_scenario（雇佣场景），人类在表达时通常会从“买（Commerce_buy）”、“卖（Commerce_sell）”或“雇佣”、“受雇”等具体视角切入，而不会用单个词直接激活整个宏观交易背景。
2. 意象图式与高阶抽象框架（Image-schematic / Abstract frames）。 用于概括跨领域的共性认知结构。例如：Reciprocality（交互性框架），它没有激活词，但作为上位框架统一了“聊天（Chatting）”中的对话双方和“交易”中的买卖双方等具有对称/交互性质的角色。
3. 中间过渡框架（Intermediate frames）。 在构建继承树时，为了避免语义跳跃过大或用于归纳共同的框架元素而设立的中间层节点（例如某些域中的中间状态过渡节点）。

#### 四、 框架实例化（Annotation Sets）与多维对齐契约
> 备注，以下均为参考 按实际裁剪，工程落地和理论指导存在偏差、比如当前设计未考虑引入语法分析

> **v2 定稿口径**：本节的 **三级绑定（`Frame → LU → Instance`）**、**字符偏移 `[start, end]` 多层对齐**、**四态生命周期状态机** 三项已并入「schema设计 · 实例层定稿契约」，成为 v2 生效契约。**零实例化（`CNI/DNI/INI`）与 GF/PT 句法层为预留未启用**（v2 不落盘，字段位置保留）。本节其余内容仅作理论参考。
>在《FrameNet II》体系（第 2、3、6 章）中，静态框架（`Frame`）在结合具体触发词元（`Lexical Unit`）与真实语料切片后，生成动态的**框架实例（Frame Instance / Annotation Set）**。本系统遵循以下四项实例化存储与校验契约：

##### 1. 三级绑定与词义隔离架构（Triple-Binding & Polysemy Isolation）

* **挂载拓扑（`Frame -> LU -> Annotation Set`）**：框架实例严禁直接挂载于抽象 `Frame` 节点下，必须通过具体的 `Lexical Unit` 作为外键中介进行二级归档。因此，`is_lexical=False` 的非词汇拓扑枢纽在结构上**严格禁止**挂载任何实例。
* **一词多义物理隔离（Polysemy Disambiguation）**：同形词元（如 `refactor` 或 `deploy`）在不同语义场景下注册为独立的 LU 实体并归属各自框架，其底层实例集（`Annotation Sets`）按 `Frame + LU` 联合主键隔离存储，消除跨框架语义串扰。

##### 2. 核心槽位完备性与零实例化补偿（Core FE Invariant & Null Instantiation）
* **核心槽位强制填充**：单条框架实例实例化时，目标框架定义的所有 `is_core=True` 核心框架元素（Core FEs）均须完成槽位绑定；`is_core=False` 外围元素按切片实际信息量按需填充。
* **零实例化（Null Instantiation, NI）显式标记**：当表层文本因句法省略或上下文承前省略导致某个 `Core FE` 缺失跨度（Span）时，实例不判定为残缺丢弃，而必须显式写入三类标准 NI 枚举值之一以维持逻辑闭环：

| NI 枚举原语 | 术语全称 | 触发条件与工程判定标准 |
|:--|:--|:--|
| **`CNI`** | Constructional Null Instantiation | **句法构式省略**：由被动语态（省略 `Agent`）或祈使句（省略主语）等语法结构导致的论元缺省。 |
| **`DNI`** | Definite Null Instantiation | **定指语境省略**：被省略的核心论元在当前会话上下文、前置切片或系统全局状态中具有唯一确定的指代实体。 |
| **`INI`** | Indefinite Null Instantiation | **泛指未明省略**：被省略的核心论元在语义上为泛指对象（如“正在执行构建 [某目标]”），无需指明具体实例。 |

##### 3. 多层平行对齐结构（Multi-Layer Span Alignment）
每条落盘的框架实例采用基于字符偏移量（Character Offsets `[start, end]`）的多层平行标注结构，与原始切片文本精确对齐：
* **Target 层（触发词层）**：记录激活当前实例的 `Lexical Unit` 字符跨度（支持分离式短语词元，如 `roll ... back`）。
* **FE 层（框架元素层）**：记录各已填充槽位对应的文本切片跨度及规范化实体值。
* **GF / PT 层（句法功能与短语类型层）**：记录各 FE 对应的表层句法特征（如主语 `Ext`、宾语 `Obj`、名词短语 `NP`、介词短语 `PP`），作为结构化特征提取输入。

##### 4. 价模式聚合与状态机追踪（Valence Pattern Aggregation & Lifecycle）
* **价模式聚类（Valence Patterns）**：存储层后台按 `FE + GF + PT` 组合签名对同一 `LU` 下的所有实例进行频次聚合，沉淀出该词元的高频句法-语义配价模板，用于辅助后续零样本槽位抽取。
* **实例生命周期状态机（Instance Status）**：每条实例携带确定性状态标记（`Created` -> `In_Progress` -> `Finished_Initial` -> `Verified`）；针对存在多视角重叠或句法歧义的复杂切片，允许在同一切片上并发挂载多个并列的 `Annotation Set`（独立标注集），分别映射至不同框架。
---

### 4.2 构建阶段 — 更新（Update Phase · `storage/frame_vault_storage.py`）

当抽取结果命中 `frame_index.json` 中已存在的 `frame_name` 时，下沉至存储层更新算子执行 4 类演化操作：

| 更新场景 | 触发条件 | 核心操作与不变量约束 |
|:--|:--|:--|
| **U1. 原地增量丰富（Enrichment）** | 命中既有 `frame_name` | **锁定原有 `definition`、`is_lexical` 与 `frame_elements` 不可变**（防止局部切片破坏已确立边界）；仅对 `lex_units`、`relations` 与 `source_info_ids` 执行幂等并集追加。 |
| **U2. 裂变剥离与迁移（Split Migration）** | 单框挂载切片超过过载阈值（默认 `15` 条）触发裂变 | 配合新建阶段生成子框架后，**从原父框架中剥离并迁移归属于子场景的 `source_info_ids` 与专属 `lex_units`**，避免父子双框在运行期冗余激活。 |
| **U3. 拓扑关系校准与防环（Calibration）** | 跨批次发现新关联或修正关系类型 | 1. **DAG 环路守卫**：对 `Inherits from`、`Subframe of`、`Perspective on` 执行 DFS 环路检测（遵循手册 Sec 6.1.5，仅允许 `Precedes` 存在状态机循环）。<br>2. **强度升级覆盖**：同一 `(source, target)` 按优先级（`Inherits from` > `Perspective on` > `Subframe of` > `Uses` > `Precedes` / `Is Causative of` / `Is Inchoative of` > `See also`）覆盖弱边。 |
| **U4. 源变更级联淘汰（Source-Driven GC）** | 代码仓 Git Diff 删除/重命名导致旧 `info_id` 失效 | 从所有关联框架的 `source_info_ids` 中剔除失效 ID；若领域自建框架归零则触发孤儿清理（原生种子永不淘汰）。 |

---

### 4.3 删除阶段（Deletion Phase · `storage/frame_vault_storage.py`）

执行**“先断引用 ➔ 后删实体 ➔ 独占切片 GC ➔ 同步注册表”**五步原子事务，彻底杜绝悬空断链：

| 删除场景 | 触发条件 | 级联策略（`DeletePolicy`）与不变量 |
|:--|:--|:--|
| **D1. 叶子/孤立框架删除** | 目标框架无任何上游入边（`in_edges[target]` 为空） | 直接移入 `.trash/<timestamp>/`（或硬删除），并回收全局引用计数归零（`ref_count == 0`）的独占 `instances/<source_info_id>.jsonl`；共享切片绝不误删。 |
| **D2. 被引用框架删除** | 存在上游入边（如 `Child --[Inherits from]--> Target`） | 支持 3 种显式策略：<br>1. **`RESTRICT`（默认）**：阻断删除并抛出 `FrameInUseError`（附上游引用清单）。<br>2. **`REPARENT`（跨级重挂载）**：若被删节点 `B` 继承自 `A`，自动将所有 `C -> B` 的继承边重写为 `C -> A`。<br>3. **`PRUNE_EDGES`（强制剥离入边）**：删除 `B` 前先从上游框架 JSON 中移除指向 `B` 的边。 |
| **D3. 实例切片级联删除** | 显式删除某 `source_info_id` 或源语料批次删除 | 回收 `instances/<source_info_id>.jsonl` ➔ 从关联框架剥离该 ID ➔ 领域自建框架 `source_info_ids` 归零时按 `D1/D2` 触发孤儿回收。 |
| **D4. 原生种子保护** | `source == "framenet_v17"` | 默认受保护，孤儿 GC 自动跳过；显式删除需传入 `force_seed=True` 且满足 `D2` 引用约束。 |

---

### 4.4 查询阶段（Query Phase · `activation/` & `storage/`）

彻底剥离组件内部求解推理，采用**“一阶认知前缀激活（零 LLM） ➔ 二阶原文切片惰性水合”**的渐进式披露架构，提供 **4 类正交算子**：

| 查询算子 | 接口签名 | 执行机制与边界控制 |
|:--|:--|:--|
| **Q1. 静态认知前缀激活（主入口）** | `activate_prefix(query, max_hops=2, include_draft=False) -> ActivationResult` | 执行五步分级归一化 ➔ 四步收敛裁决 ➔ 沿**正向出边白名单**（排除 `See also`，严禁沿入边向下扩散防爆炸）BFS 扩散。仅返回激活框架的 `definition`、`Core FEs` 必填槽位清单、背景约束与 `source_info_ids` 句柄（`300~800` Tokens）。 |
| **Q2. 逐字事实按需水合** | `load_contents(source_info_ids, max_chars_per_info=4000) -> str` | 根据 Q1 返回的引用句柄，按主键读取 `instances/<source_info_id>.jsonl`（命中 `mtime` 缓存 `<1ms`），逐字行平铺输出并附带 `bind_status` / `frame_name`；缺失 ID 显式标注 `[NOT_FOUND]`。 |
| **Q3. 拓扑邻域与谱系探索** | `inspect_frame(frame_name, direction="both", hops=1) -> FrameTopologyView` | 查询内存双向邻接表，返回完整 `FrameDefinition`（含 `Peripheral FEs`）及上下游关系（含 `See also` 易混边界对比提示）。 |
| **Q4. 注册表与元数据检索** | `search_catalog(keyword=None, scheme=None, domain=None) -> List[FrameSummary]` | 毫秒级扫描内存派生注册表 `frame_index.json` 或按 `SourceURI` 协议/路径前缀反查关联框架。 |

> **投影重建入口（写入侧唯一合法路径）**：`FrameVaultStorage.rebuild_projections() -> ProjectionReport`，幂等可重复执行，链路为 `instances/` ➔ 场景层 `source_info_ids` + 链接层 `annotations[]`（每 `(lu, frame)` ≤ 20，按 `weight` 择优）与 `valences[].total_annotated` + `publish/anno_index.json`。返回 `violations`（C1–C5 硬违规）与 `orphan_frames`（**派生归零且缓存句柄也无可解析实例文件**，即完全无证据可消费，待 `D1/D2` 回收）；`is_clean` = 两者皆空。阶段一 draft 未回填的过渡态（框架缓存句柄仍可解析、只是尚无绑定记录）**不算违规也不算孤儿**，避免合法过渡期误判。实例层未启用时直接返回空报告，存量库零副作用。链接层模板化文本由实例逐字原文确定性折叠生成（FE 槽位值 ➔ `<*>`，URL/TS/NUM ➔ 占位符），因此 AI 无需也无法手写该字段。

---

## 5. 运行期激活计分与多框架收敛算法（Thresholds & Convergence）

### 5.1 五步分级激活管道（读写同源，中英混合双轨并行）

针对任意输入（纯英文、纯中文或中英混合），**严禁混合输入跳过确定性规则**：

1. **标识符拆分与分流**：拆分驼峰/蛇形英文标识（`AuthMiddleware` ➔ `["auth", "middleware"]`），提取中文连续片段。
2. **别名归一化**：中英各自查轻量 `alias_map.json`（如 `"k8s" -> "kubernetes"`，`"重构" -> "refactor"`）。
3. **双轨并行确定性匹配（`<1ms`，仅检索 `is_lexical=True` 且符合 `status` 准入条件的框架）**：
   * **英文轨道**：剥离 `.v/.n/.a/.prep` 后缀后走 `WordNetLemmatizer`（动词 `v` / 名词 `n` 双重还原）➔ 查内存 `lu_index`。
   * **中文轨道**：先查精确子串（Exact Substring）➔ 未命中再走双字滑窗重叠（Bigram）。
4. **门控判定**：双轨融合后是否存在得分 `>= 0.55` 的候选框架？若命中则进入第 5.3 节四步收敛（跳过向量）；若全灭则降级进入第 5 步。
5. **向量语义降级与空兜底**：计算 Query 与预缓存 `Frame 摘要/LU` 向量的余弦相似度；达标（`>= 0.72`）返回 Top-K，仍未达标返回空激活（`Empty Activation`）。

### 5.2 统一计分表与收敛阈值常量

| 规则 / 常量名 | 数值设定 | 说明与设防目的 |
|:--|:--|:--|
| `SCORE_EXACT_MATCH` | **`1.0`** | 别名精确映射 / 中文精确子串完整命中。 |
| `SCORE_LEMMA_MATCH` | **`0.9`** | `WordNetLemmatizer` 形态学还原命中英文 LU（如 `refactored` ➔ `refactor`）。 |
| `SCORE_BIGRAM_MAX` | **`0.6 × overlap_ratio`** | 中文双字滑窗按重叠率比例计分。 |
| `SCORE_BILINGUAL_BONUS` | **`+0.3`** | 同一框架 `F` 同时被英文轨道与中文轨道命中时叠加共振奖励。 |
| `DETERMINISTIC_MIN_SCORE` | **`0.55`** | 确定性初筛线（单个英文还原词或中文精确词直接过线；纯中文 Bigram 需 ≥ 92% 重叠率才过线）。 |
| `RELATIVE_MARGIN_RATIO` | **`0.65`** | 相对落差剪枝线（候选分必须 `>= S_max * 0.65`，斩断高置信主框架身后的低分长尾噪声）。 |
| `VECTOR_MIN_SIMILARITY` | **`0.72`** | 向量兜底最低余弦相似度；低于此值静默返回空激活。 |
| `MAX_ENTRY_FRAMES` | **`3`** | 单次激活保留的最多入口框架硬上限。 |

### 5.3 多框架收敛四步管道

1. **绝对阈值初筛**：过滤所有 `S_i < 0.55` 的弱匹配项。
2. **相对落差剪枝**：按得分降序取最高分 `S_max`，剔除所有 `S_i < S_max * 0.65` 的长尾候选。
3. **图关系拓扑吞并**：检查剩余候选间的 1 跳关系，若同时存在子框架与父框架（`Child --[Inherits from]--> Parent`），**移除父框架并将部分得分累加至子框架**，避免后续扩散重复渲染父约束。
4. **硬上限截断**：取前 `MAX_ENTRY_FRAMES = 3` 个作为最终入口框架，沿正向出边白名单 BFS 扩散 `max_hops` 跳并渲染静态前缀。

---

## 6. 三项运行期安全保险丝（Production Guardrails）

1. **记忆双轨衔接与准入状态位（`draft` vs `verified`）**：
   * 保留现有 `components/internal_knowledge/memory/` 子包（`SessionVaultPool` 会话工作记忆 + `UserMemoryStore` L3 用户画像）；调整后台沉淀算子 `promote_op.py`，将验真通过的会话切片送入 `FrameExtractor ➔ FrameVaultStorage`，产出的框架默认标记 `status="draft"`（离线脚本与人工确认框架为 `"verified"`）。运行期 `activate_prefix` 默认仅激活 `"verified"`（或按配置开启 `"draft"` 灰度），防止幻觉框架污染生产上下文。
2. **单写者多读者并发锁（Single-Writer / Lock-Free Reader）**：
   * 所有构建写操作（新建/更新/删除）通过 Vault 级写锁串行化执行，单文件采用 `.tmp ➔ os.replace()` 原子落盘，并在提交末尾通过 Copy-on-Write 原子切换内存索引快照（`lu_index`、双向邻接表、向量矩阵）；所有读操作（Q1–Q4）全程无锁并发读取不可变内存快照，杜绝跨文件拓扑竞态。
3. **启动期与周期自愈校验（`verify_integrity() -> HealthReport`）**：
   * 启动时执行 `<20ms` 全量确定性健康扫描：① 校验所有 `relations.target_frame` 存在性（缺失且属原生 `framenet_v17` 则自动懒加载自愈，否则报告断链）；② 校验 `source_info_ids` 在 `instances/` 中的物理存在性（实例层未启用时回落 legacy `information/`，保证存量库兼容）；③ 校验 `frame_index.json` 与 `frames/*.json` 的一致性并在漂移时自动重建；④ 实例层启用后追加 C1–C5 跨层完整性校验（断指针 / 越界绑定 / 投影失联 / 跨层串扰 / 偏移漂移）。

---

## 7. 实施路线图与验收标准

### 7.1 代码裁剪与新增实施批次（单文件严格 `<= 220` 行）

* **保留与微调**：`acquisition/`（删除 `workspace_gap_router.py`，修复 `factory.py` 重复扫描）、`organization/plugins/info_evaluator.py`、`schemas/source_uri.py`、`schemas/information.py`、`memory/`（`promote_op.py` 对接新引擎）。
* **彻底删除**：`application/`、`schemas/resolve_problem.py`、`labeling.py`、`relating_concepts.py`、`ontology.py`、`wiki_governance.py`、`schemas/artifacts/`、`organization/plugins/label_extractor.py`、`relation_builder.py`、`ontology_clusterer.py`。
* **分批落地代码清单**：
  * **第 1 批（契约与全生命周期存储）**：`schemas/frame.py`、`schemas/pipeline_envelope.py`、`storage/frame_vault_storage.py`（新建懒加载、更新 U1–U4、删除 D1–D4、单写者锁、`frame_index.json` 派生维护与 `verify_integrity`）。
  * **第 2 批（激活归一化与静态前缀编译）**：`activation/normalizer.py`、`activation/prefix_compiler.py`（五步双轨归一化、计分与四步收敛、静态前缀编译）。
  * **第 3 批（抽取插件、总控门面与 XML 编译器）**：`organization/plugins/frame_extractor.py`（嵌入手册第 2 章准则）、`internal_knowledge_engine.py`、`factory.py`、`scripts/export_framenet_xml.py`。

### 7.2 里程碑验收基准（5 大基准推演全部通过）

1. **双轨共振 + 噪声剪枝**：`"帮我重构这个模块，做一下 refactor in this file"` ➔ 精确锁定单一入口 `Code_refactoring`（`2.2` 分，剪掉 `0.9` 分的 `File_system`），扩散带出 `Translating` 约束。
2. **父子拓扑吞并**：`"重构并重新编写这段解析逻辑"` ➔ `Code_refactoring` 自动吞并父框架 `Intentionally_create`，零重复父约束渲染。
3. **跨语言复合多意图**：`"把 Python AST 翻译成 JSON Schema"` ➔ 保留并列 3 入口（`Code_parsing`、`Translating`、`Data_serialization`），渲染联合认知前缀。
4. **OOV 向量兜底**：`"排查服务雪崩时的熔断降级链路"` ➔ 确定性双轨未过 `0.55`，自动降级向量匹配（`>= 0.72`）唤醒 `Circuit_breaker` 与 `Failure_handling`。
5. **无关输入静默兜底**：`"今天下午三点帮我订一杯美式咖啡"` ➔ 返回空激活（`Empty Activation`），零污染外部上下文。