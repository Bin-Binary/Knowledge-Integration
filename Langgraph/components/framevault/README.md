# FrameVault — 框架语义知识底座引擎

Agent 的外置记忆体：把领域语料沉淀为「框架（Frame）→ 框架元素（FE）→ 逐字实例」三层归档，读写在物理上分离。

- **写侧离线**：`KnowledgeBaseWriter` 投料、建帧、标注、事务回填、投影重建。所有写操作经单写者锁串行化。
- **读侧在线**：`KnowledgeBaseReader` 零 LLM、零锁的确定性激活，再按需惰性水合逐字证据。
- **自迭代**：新语料落为未绑定单元，离线周期经 `SemanticModeler` 协议调用你注入的模型完成建帧与标注，全程过门禁。
- 纯标准库，Python ≥ 3.10。引擎自身不含任何大模型调用。

## 安装与验证

```bash
pip install .            # 可选：pip install ".[nltk]" 启用 WordNet 词形还原
python -m pytest -q      # 66 项测试
PYTHONPATH=. python examples/demo.py
PYTHONPATH=. python examples/seed_framenet.py   # 基于本地 framenet_v17 冷启动种子框架并激活
```

## 存储形态

```text
<vault_root>/
├── frames/<FrameName>.json        # 场景层：定义 + FE + 词元 + 关系出边 + 状态 + schema_version
├── instances/<source_info_id>.jsonl  # 实例层：唯一逐字事实源，一行一条记录，字符偏移
├── lex_units/<lu>.json             # 链接层：纯派生投影（绑定框架 + ≤N 条模板化代表样本）
├── sources/<source_info_id>.json   # 批次元数据：来源 URI 与原始投料指纹（投料本身不落盘）
├── publish/                        # 派生索引：anno_index.json / frame_index.json / tx_seq.json
├── .snapshots/                     # 写前快照 snap_{tx_seq}，回滚依据
├── .trash/  dlq/                   # 软删除隔离区；Stage 0 死信队列
└── alias_map.json                  # 可选：领域别名（k8s → kubernetes）
```

两条硬约束：**证据不可压缩，只压缩索引**；**实例层是唯一事实源，其余全部可由它重建**。

## 快速开始

```python
from framevault import (
    AnnotationDraft, FeLabel, FeTier, FrameDefinition, FrameElement, FrameRelation,
    KnowledgeBaseReader, KnowledgeBaseWriter, RelationType, TargetLabel, make_label, units_from_log,
)

writer = KnowledgeBaseWriter("./vault")
# Stage 1：契约。门禁（核心槽位非空、词元合法、关系无断链与环）全过才发布 ACTIVE，否则停在 DRAFT。
scenario = FrameDefinition("Download_attempt", "一次完整下载尝试的场景枢纽。", (FrameElement("Attempt", "一次尝试"),))
download = FrameDefinition(
    "File_download", "从远程源获取文件的正常下载流程。",
    (FrameElement("Source", "下载文件的远程源地址。"), FrameElement("Count", "文件数量。", FeTier.PERIPHERAL)),
    ("download.v", "下载"),                               # 词元：中英混排
    (FrameRelation(RelationType.SUBFRAME_OF, "Download_attempt"),),  # 关系出边内聚于起点框架
)
assert writer.submit_frame(scenario).active and writer.submit_frame(download).active

# Stage 0 投料：只做删除式去噪，落为未绑定单元；同批重跑幂等。
sid = writer.land_batch(units_from_log(["Downloading from https://registry.npmjs.org/pkg.tar.gz"]),
                        source_uri="s3://build.log").source_info_id

# Stage 2：一句一目标词的标注。核心槽位闭合、跨度不交叉、DNI 锚点有效才翻 Verified，否则落 Rejected。
text = writer.batches.read(sid)[0].text_raw
target = make_label(TargetLabel, text, [(0, 11)], "download.v")
source = make_label(FeLabel, text, [(16, 45)], "Source")
result = writer.annotate(AnnotationDraft(sid, 1, 0, target, "File_download", (source,)))
assert result.bind_status.value == "Verified", result.reject_reason

assert writer.verify_integrity().is_clean   # 启动/周期自愈健康检查

reader = KnowledgeBaseReader("./vault")      # 在线读侧：不取锁、不写盘
result = reader.activate_prefix("帮我下载依赖并 download")
print(reader.render(result))                 # 一阶：静态认知前缀（只有索引，没有证据正文）
print(reader.load_contents(result.handles))  # 二阶：按句柄惰性水合逐字证据
```

## 写侧（离线）

| 操作 | 说明 |
|:--|:--|
| `land_batch(units, kind=, source_uri=, raw_body=)` | Stage 0。`kind` 为 LOG / DOC / CODE / CONFIG，决定分句规则；被拦截单元进 `dlq/` |
| `annotate(draft)` | Stage 2。目标框架处于 `MUTATING/BACKFILLING` 时抛 `FrameLockedError` 阻塞 |
| `submit_frame(frame)` | Stage 1 + U1：已 ACTIVE 的框架只允许并集追加词元与关系，结构变更须走事务 |
| `mark_golden(anno_ids)` | 人工核验通过，登记为黄金集 |
| `mutate_frame(name, mutator)` | Stage 4：加锁 → 快照 → 原地重构 → 拓扑门禁 → 回填 → 黄金回归 → 提交/回滚 |
| `delete_frame(name, policy)` | D1/D2：`RESTRICT`（默认，被引用即阻断）/ `REPARENT` / `PRUNE_EDGES`；实例解绑回未绑定单元 |
| `delete_batch` / `deprecate_frame` | D3：批次删除后由 `rebuild_projections()` 报告孤儿框架 |
| `rebuild_projections()` | `instances/` → 场景层缓存、链接层、反向索引；幂等 |
| `verify_integrity()` | C1–C5 跨层校验、断链、句柄；投影漂移自动重建；可注入 `seed_loader` 自愈原生种子 |
| `stats()` | 未绑定单元数、过载框架，供自迭代调度 |

事务号 `tx_seq` 全局单调递增；快照与回滚以它为键。

## 自迭代：离线周期

```python
from framevault import run_cycle

class MyModeler:                       # 由你实现；引擎不绑定任何模型
    def propose_frames(self, samples): ...            # 该建哪些帧 -> list[FrameDefinition]
    def propose_targets(self, record): ...            # 可选：为目标词选取提供语义判断
    def annotate(self, record, target, candidates): ...  # 消歧并给出槽位 -> AnnotationDraft | None

report = run_cycle(writer, MyModeler())  # 无模型时传 None：只统计待建模规模
```

周期内按句序升序处理（跨句指代的前置句必须先 `Verified`）。候选目标词由 `suggest_targets()` 用与读侧**同一套**归一化与计分给出，实现读写同源。

## 读侧（在线）

| 算子 | 说明 |
|:--|:--|
| `activate_prefix(query, max_hops=None, include_draft=False)` | 五步归一化 → 双轨确定性计分 → 四步收敛 → 向量兜底（可选注入）→ 沿出边 BFS。只有 `ACTIVE` 框架可激活 |
| `render(result)` | 编译静态认知前缀：定义、核心/外围槽位、关系、证据句柄 |
| `load_contents(handles, max_chars_per_info=None)` | 按句柄水合逐字行并带绑定状态；缺失显式 `[NOT_FOUND]` |
| `inspect_frame(name, direction)` / `search_catalog(keyword)` | 谱系与注册表 |
| `reload()` | Copy-on-Write 换入新快照，进行中的读操作仍持有旧快照 |

四步收敛：绝对阈值 0.55 → 相对落差 0.65 → 子框架吞并同时候选的父框架 → 最多 3 个入口框架。数值都在 `ScoreConfig` 里可调。

## 配置

全部带零配置默认值；未知字段直接报错。

```python
from framevault import EngineConfig
config = EngineConfig.from_mapping({
    "score": {"min_score": 0.55, "max_entry_frames": 3},
    "writer": {"min_golden_for_mutation": 20, "split_overload_threshold": 15, "mutation_backfill": "ini"},
    "max_annotations_per_lu": 20, "max_hops": 2, "lemmatizer": "auto", "alias_map": {"重构": "refactor"},
})
```

## 门禁清单

| 阶段 | 门禁 | 失败动作 |
|:--|:--|:--|
| 0 投料 | 0.1 单元闭合 · 0.2 字符洁净（占位符/控制符/Markdown 噪声）· 0.3 坐标单调 | 进死信队列 |
| 1 建帧 | 1.1 核心槽位非空 · 1.2 词元合法且不重复 · 1.3 CoreSet 只引用核心槽位 · 1.4 无自环 | 停在 DRAFT，拒绝标注 |
| 2 标注 | 2.0 目标词已绑定 · 2.1 版本一致 · 2.2 核心闭合（显性 ∪ NI ∪ CoreSet）· 2.3 跨度不交叉 · 2.4 DNI 锚点指向已 Verified 的前置句 | 落 Rejected 并返回错误码 |
| 4 拓扑 | 4.0 无断链 · 4.1 继承覆盖 100% 且无环 · 4.2 Precedes 共父且无环 | 建帧不发布；事务回滚 |
| 4 回归 | 4.4 黄金集闭合率 100%、显性跨度零偏移、黄金记录不降级 | 从快照回滚 |
| 完整性 | C1 断指针 · C2 越界绑定 · C3 投影失联 · C4 跨层串扰 · C5 偏移漂移 | `verify_integrity()` 报告；投影漂移自愈 |

## 相对设计稿的改动

这些是实现时做的裁决，都可以回退：

1. **链接层改为全派生**。`bound_frames` 由各框架的 `lex_units` 推导，模型只需要写 `frames/`，消除了「场景 ↔ 链接」双向手工维护的漂移源。
2. **`anno_id` 加入目标词跨度**。同一句的多个目标词各得一条记录、互不撞键；未绑定单元的主键不含目标词，因此同批重跑仍然幂等。
3. **跨度支持多段**。`SpanLabel.spans` 是 `[[start, end), …]`，可直接表达 `勾勒…出`、`roll … back`。
4. **零实例化落盘，句法层不落盘**。`labels` 存显性槽位，`nulls` 存 CNI/DNI/INI（DNI 带句坐标锚点）。PT/GF 依赖依存句法分析，未实现。
5. **三套状态合并为两套**。框架 `DRAFT → ACTIVE → MUTATING/BACKFILLING → ACTIVE`（另有 `DEPRECATED`）；实例 `Created → … → Verified | Rejected`。
6. **黄金集是原地修改的前置条件，不是激活的前置条件**。否则现有库会立刻整体不可用。门槛 `min_golden_for_mutation` 默认 20。
7. **FE 三级分类与 CoreSet 进入契约**。`FeTier` 为 Core / Peripheral / Extra-Thematic；互斥核心槽位用 `core_sets` 声明。
8. **原链接层里的正则抽取规则未保留**。它和「配价模式」是同名异义，且规则应由实例层挖掘，不属于契约层。

## 未包含

- 依存句法分析、PT/GF 标注与配价模式统计。
- 向量索引的实现：`KnowledgeBaseReader(root, vector_index=…)` 只约定 `similar(query) -> [(frame_name, 相似度)]`。
- Drain3 模板聚类：以 `units_from_log(…, template_freq=…)` 的形式接入。
- `nltk.corpus.framenet` 的种子加载器：`KnowledgeBaseWriter(root, seed_loader=…)` 只约定 `name -> dict | None`。

## 约束

源文件单文件 ≤ 220 行、单函数 ≤ 40 行。`python tools/audit_limits.py framevault tests` 可复核。