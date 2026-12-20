# SPEC：框架语义驱动的知识层重构（Frame-Semantic Knowledge Layer）

> **归档路径**：`docs/spec/SPEC-框架语义驱动的知识层重构.md`
> **主责组件**：`components/internal_knowledge`（存储与检索）、`components/planning`（规划）
> **协同模块**：`infra/budget`（预算解析）、`components/reflection`（反思冒泡）、`skills/okl-authoring`（ingest 模板）
> **状态**：草案（Draft v0.4）
> **v0.2 变更**：新增 §2.5「既有骨架评估与 9 条发现 + 分级裁决」（含静态校验 + 动态冒烟双证据）；§2.4 / §5 / §7 / §8 / §9 相应修订；实施起点由「从零建 5 个文件」改为「复用 `incident_triage` 的 schema 形状与校验思想，域数据与运行时不复用」。
> **v0.4 变更（本轮）**：§7.1 执行细节整体外移到 [SPEC-知识底座实战推演协议.md](file:///c:/lbyier/code_repo/knowledge-integration/Langgraph/docs/spec/SPEC-知识底座实战推演协议.md)（避免双份判据）；§7.0 准入门追加第 6 条「S1 传感器」；主语修正为「底座 K / 任务 T1..TN」，`code-kb` 与 `incident_triage` 降为平级实例。
> **v0.3 变更**：锚定事实——`incident_triage` 是「日志根因定位」域、`scripts/` 无 triage 运行时、动态冒烟脚本为临时编写。据此把 9 条发现分为 A（升格为 code-kb 不变量）/ B（设计反例）/ C（与本主进度无关）三类；§7.0 准入门改为只校验 code-kb 框架网；第 0 批从「修 incident_triage」改为「写 code-kb 校验器」；A/B 规模口径按 `terrain_scan.md` 修正为 5 流程 + 12 子模块。
> **基线证据**：R5 全通关实测 `sess_r5_20261217`（`docs/reports/长程任务分析报告5.md`）
> **战略定位**：把知识层从「词面召回」升级为「框架激活」，使 R5 诊断出的 R2（读放大）、R3（轮次超载）、R7（并发超限）从「补丁抑制」转为「结构性消因」。
> **两条不可逾越的硬约束**：① **证据不可压缩，只压缩索引**；② **单一 FE schema，禁止双份维护**。

---

## 0. 认知备忘（Why）

### 0.1 为什么用框架语义学替代现有知识结构：五条理由逐条判定

用户提出的五条理由，逐条对照实测证据给出判定，避免把「直觉正确」当成「已验证」：

| # | 理由 | 判定 | 依据 / 必须修的地方 |
|:--|:--|:--|:--|
| ① | 天然的场景内聚与鲜明特征 | **成立，但代码域是多对多** | 一个函数常同时参与多个流程，不能「一页一框架」。FrameNet 已给出答案：用 **Perspective 框架**（交易场景中 `Commerce_buy` / `Commerce_sell` / `Commerce_collect` / `Commerce_pay` 即同一子链的四个视角） |
| ② | 最小的场景完备性 | **半成立，且有层级边界** | FE 集是「够**识别**场景」，不是「够**填**字段」。实证：`Commerce_buy` 的核心 FE 只有 `Buyer` / `Goods`，而 `Money` / `Seller` 是**外围** FE（「I bought a coat」不提钱也成立），且**没有任何质量/属性 FE**。故最小性在**场景层**成立，在**字段层**不成立 |
| ③ | 可生长的场景关联（框架间关系） | **最强，且是决定性优势** | 相对现行 `3 生命周期 × 4 粒度` 网格：**加维度=重建**（所有路径失效）；**加边=追加**（只影响局部）。这是「自迭代系统」唯一能承受的生长方式 |
| ④ | 结构性基本正确的语义压缩 | **成立，但方向必须改** | 167 篇 / 1.57 MB 是**证据**，不可压。可压的是「哪一页在说什么」→ `frame + FE`，压缩比约 **8–100 : 1**。压错方向即制造 R2 |
| ⑤ | 统一的激活方式 | **成立，且是闭环的必要条件** | 现状 ingest 走 skill（`okl-ingest`）、query 走分词召回（`local_markdown_storage._tokenize`），两条路不通。同一场景「写进去」与「取出来」必须共用一条激活路径 |

**一句话边界**：框架层压缩的是**索引**，不是**证据**。证据必须留指针（`path:line` + 摘要），否则 R5 中「501 次事后折叠 → 取证丢失 → 重读」的循环会原样重演。

### 0.2 「双轨」的准确含义：一份 artifact，两个投影

**双轨成立，但必须限定为「一份 artifact，两个投影」，不是「写两份」。**

理由来自 R5 的三处真实 bug，它们的本质是**同一事实存在两套约定**：

| 缺陷 | 生成侧约定 | 解析侧约定 | 后果 |
|:--|:--|:--|:--|
| R4 | `task_type: complex_plan/write\|2_3`（下划线） | `complex_plan/write\|2-3`（连字符） | 候选卡**永不被命中** |
| R6 | `max_rounds`（legacy 别名） | `max_worker_rounds`（现行） | 采纳即把轮次预算腰斩 33% |
| R5 | `max_step_relays: 22`（会话累计熔断量级） | 单步接力上限（实测 2/3） | 语义上等于取消接力保护 |

**若知识层采用「双份维护」，将在知识层重演同一类漂移，且成本更高（体量从 19 个预算键放大到全部 FE）。**

因此双轨的准确定义是：

```
单一事实源（artifact）──┬──► 人向投影（叙述：可读、有论证、有上下文）
                        └──► 机器向投影（槽位视图 + 指针：可查、可验、可复算）
                 两者共享同一 FE schema（frame_id / fe[] / rel[] / lu[]）
```

**方向由「作者是谁」决定，不由「读者是谁」决定。** 这一条已被现有物理结构证实：

| 域 | 作者 | 方向 | 证据 |
|:--|:--|:--|:--|
| `00_architecture` | 人类 | **叙述 → 槽位**（散文是一手，槽位派生） | [00_architecture/README.md](file:///c:/lbyier/code_repo/knowledge-integration/workspace/knowledge_vault/loomis-spatial-vault/00_architecture/README.md#L1-L4)：「仅限人类维护；知识库引擎仅作 `gold` 级只读采集源，**严禁写入**」 |
| `20_wiki` | 引擎 | **证据 → 槽位 + 叙述**（证据是一手，两者皆派生） | [20_wiki/README.md](file:///c:/lbyier/code_repo/knowledge-integration/workspace/knowledge_vault/loomis-spatial-vault/20_wiki/README.md#L1-L3)：「自动化流水线**仅允许写入 `debug/`**；人工审核后拖拽至 `release/` 或 `gold/`」 |
| `10_inbox` | 外部投喂 | **原始素材**（未加工，无投影） | [10_inbox/README.md](file:///c:/lbyier/code_repo/knowledge-integration/workspace/knowledge_vault/loomis-spatial-vault/10_inbox/README.md#L1-L3) |

**结论：双轨不是新发明，它是 vault 的既有拓扑；当前缺的不是「第二条轨道」，而是「两条轨道共享的 FE schema」。**

### 0.3 三层结构：证据 / 槽位 / 叙述（回应「给人看的那段是不是槽位候选」）

**判定：方向对，但存在一个层级错位，必须修正。**

需要严格区分三样东西：

| 层 | 内容 | 性质 | 可否压缩 |
|:--|:--|:--|:--|
| **L2 证据** | 一手原文片段（代码 / 日志 / 文档原句） | 不可归一化，但**可定位** | **不可压**，只留指针 |
| **L1 槽位** | 某 frame 的 FE 值（类型化 + 归一化 + 带指针） | 可验、可复算 | 可压至 8–100 : 1 |
| **L0 叙述** | 给人读的散文（有论证、有上下文、有过渡） | 有损、歧义 | 可压，但不可作为槽位来源 |

**关键修正：L0 叙述是「路标」，L2 证据才是「候选池」，L1 槽位是「从候选池选出并归一化、且带指针的值」。**

以 R5 的一条真实信息为例：

```
L2 证据：components/planning/dispatcher.py:120-201（原文：并行宽度由规划器自选）
L1 槽位：frame = Constraint_violation
         Violated_rule  = max_concurrency      ← 指向预算键
         Actual_value   = 7                    ← 日志 Turn #4
         Allowed_value  = 6                    ← budget.defaults
         Locus          = dispatcher.py:120-201
L0 叙述：「规划器未钳制并发，计划声明宽度 7 超出预算 6，属实现与预算漂移。」
```

**为什么不能「从叙述抽槽位」**：上面这段叙述里**没有出现 7 和 6**——读者需要自己回到日志与预算表才能得到。若让槽位从叙述里抽取，就是**二手转述**：不可复算、且引入幻觉。这与报告 5 §10.1 已确立的口径原则完全一致（账单项必须外部权威口径，因为日志无法自采）——**槽位值必须来自一手证据，否则不可复算**。

**唯一例外**：`00_architecture` 这类 human-authored 内容，叙述本身是一手（人类写下「输出格式规范」即为权威），此时槽位是派生。方向由作者决定（见 §0.2）。

---

## 1. 现状实测：召回不缺速度，缺「准」与「小」

### 1.1 现行召回内核

实现位于 [local_markdown_storage.py](file:///c:/lbyier/code_repo/knowledge-integration/Langgraph/components/internal_knowledge/storage/local_markdown_storage.py#L286-L305)：

```
base_recall   = |q ∩ doc| / |q|
summary_bonus = 0.5 * |q ∩ summary| / |q|
final_score   = (base_recall + summary_bonus) * stage_weight * layer_boost
top_k = 8  →  前 4 名各扩 1 跳 bottom_links  →  去重上限 10
```

### 1.2 三个结构性缺陷

| 缺陷 | 机制 | 后果 |
|:--|:--|:--|
| **无 IDF** | 每个 token 等权 | 高频 token（`def` / `self` / `的`）主导排序，区分度趋零 |
| **长文档天然占优** | 分母固定为 `|q|`，分子为交集 | 页越长越容易凑满 query token，命中率饱和至 1.0 |
| **无同义 / 无上下位** | 分词为 CJK 双字滑窗 + 标识符（`_tokenize`） | 「装配」≠「assemble」，「规划」≠「计划」 |

### 1.3 量化与因果链修正

- 知识库规模：**167 篇 / 1.57 MB**，均 **9.4 KB/页**；
- 召回日志实测：`累计去重=10`（与 `top_k=8` + 前 4 名各扩 1 跳的上限完全吻合）；
- R5 行为证据：`read_file` **786 次 / 234 唯一路径 = 冗余 552 次（70.2%）**；控熵剪切 **501 次**；`.template.md` 重读 **156 次**；`Round #1` 冷启动 **41 次**；前缀命中率 **58.7%**；`Miss/Output` **9.90 : 1**。

**因果链修正（对报告 5 §4.1 的补正）**：

```
报告 5 的判断：工具层重读（R2）→ 上下文爆 → 折叠 → 前缀失效 → 再重读
本 SPEC 的修正：召回层先选错页（选「字多的大页」而非「对的那个场景页」）
                → worker 读大页 → 上下文爆 → 501 次折叠 → 前缀失效 → 再重读
```

**重读的第一因在召回层，不在工具层。** 替换召回内核比加读缓存更上游。

---

## 2. 目标架构

### 2.1 六阶段流程（用户提出的流程，含两处必须修正）

```
① 激活词  →  ② 激活入框架  →  ③ 遍历框架关系  →  ④ 生成静态模板
   LU 倒排     top-k + 置信度    关系白名单         L0 全局唯一
   + IDF      + 未命中兜底       + 硬上限          （非按框架生成）
                                    ↓
                        ⑤ 生成计划  →  ⑥ 执行
                        步骤=子框架     验收=FE 齐全
                        宽度=反链
```

| 段 | 现状对应 | 判定 | 必须修的地方 |
|:--|:--|:--|:--|
| ① 激活词 | 仅分词 | **缺失** | 需 LU 倒排表 + IDF 权重，而非「分词」 |
| ② 激活入框架 | 无（召回直返页） | **缺失** | 需 top-k 框架 + 置信度 + **未命中兜底**（不可静默） |
| ③ 遍历关系 | 有（`bottom_links` 1 跳） | 半成品 | 需**关系类型白名单**，否则 2 跳爆炸 |
| ④ 静态模板 | 有 6 个 `.template.md` | **会失效** | 模板必须**全局唯一**（见 §2.2） |
| ⑤ 生成计划 | LLM 自由生成 28 步 | **最大收益点** | 步骤=子框架；宽度=反链（计算值） |
| ⑥ 执行 | worker 自由发挥 | 可改 | 验收=FE 齐全（机械闸门） |

### 2.2 修正 A：静态模板必须全局唯一，否则前缀缓存归零

前缀缓存是**字节级前缀相同**才命中。若「按框架生成模板」，20 个框架 = 20 种前缀 = 41 个 worker 互不命中——等于没做，还额外付出生成成本。

正确分层：

```
L0 全局骨架  ≈1.5 KB   frontmatter 键序 + FE 槽位语法 + 收卷格式   ← 字节级唯一，41 棒共享
L1 框架槽位表 ≈0.5 KB   该框架 FE 清单 + 关系边                     ← 按框架变
L2 证据指针   ≈1 KB     path:line + 一行摘要                        ← 按步变
```

只有 **L0** 参与缓存共享，但 L0 是 41 棒共享的，收益已经足够（对应报告 5 §12.2 的 `template_skeleton_prefix`）。
**风险提示**：「生成静态模板」若被实现为「每框架一套」，一字之差，收益归零。

### 2.3 修正 B：关系遍历必须按类型白名单

实证量级：交易框架 2 跳 = 40 个框架；代码域 2 跳大概率 100+。规则：

- **只走** `Inherits from` / `Uses` / `Perspective on`（正向、收敛）；
- **不走** `Is Used by` / `Is Inherited by` / `Is Perspectivized in`（反向、发散）；
- 硬上限：**1 跳全收，2 跳只收 `Inherits from`**。

否则「遍历框架关系」会变成「把整个框架网塞进上下文」，比现有读放大更贵。

### 2.4 框架层文件：复用既有骨架，只补缺口（不重造）

**修订（v0.2）**：原计划「从零新建 5 个文件」，现改为「**复用 `components-incident_triage` 的 `frame / FE / LU / quick_fill / relations` 四件套**，仅补它没有的 5 项」。既有骨架已完成形式化约束的机器校验（详见 §2.5），重造即等于把已经验证过的资产丢弃。

需补的 5 项（其余沿用骨架）：

```
workspace/frame-net/frame_index.yaml           # 机器可读索引（现 frame_index.md 为人类表格，不可解析）
workspace/frame-net/lu_index.yaml              # LU 倒排 + IDF 权重（骨架的 LU 无 weight，见 §2.5 P1-④）
skills/okl-authoring/templates/_skeleton.md    # L0 全局唯一骨架
plan schema 增字段：step.frame_id / step.expected_rounds
frame_type 字段 + frame_id ↔ 文件名绑定不变量   # 见 §2.5 P0-③
```

**现状缺口**：`frame_index.md` 共 **1,222 个框架**（表格行 1,224 − 2 行表头），但为 Markdown 表格，**不可机器解析**，且无 FE、无 LU、无关系方向字段。

### 2.5 既有骨架评估：`components-incident_triage` 四件套（9 条发现，分三类处置）

**结论先行**：**不重造骨架，但只吸收形状，不继承域逻辑。** `incident_triage` 已落地 `frame / FE / LU / quick_fill / relations` 完整四件套，且**形式化约束可机器校验**（本 SPEC §2.3 的「关系白名单」只有自然语言，无法 Fail-Fast，这一点骨架强于本 SPEC）。

**复用边界（三档，必须先划清）**：

| 档 | 内容 | 处置 |
|:--|:--|:--|
| **可复用（升格）** | YAML **schema 形状**：`core_elements` / `peripheral_elements` / `lexical_units` / `quick_fill` / `context_overrides` / `relations` / `evolution_meta` 的字段设计；C1–C12 的**校验思想**（单射 / 互斥 / 子集闭合 / DAG 无环） | 直接写成 code-kb 框架网的校验器 |
| **不复用（域特定）** | 3 个 frame 的**数据**、`noise_pool` 的日志词表、`co_occurrence` 的日志路由——全部是「日志根因定位」域产物 | 丢弃，code-kb 从零标注 |
| **不可复用（不存在）** | 运行时实现。[scripts/](file:///c:/lbyier/code_repo/knowledge-integration/Langgraph/docs/spec/components-incident_triage/scripts) **只有两个目录初始化脚本**（`init_inbox_dirs.py` / `init_wiki_dirs.py`），SPEC_01 的阶段 1–4 **从未实现** | code-kb 运行时另写 |

**因此，下文的 9 条发现不是「待修任务清单」，而是「三类不同性质的问题」**——见 §2.5.2 的分级裁决。

#### 2.5.0 资产清单

| 文件 | 内容 |
|:--|:--|
| [SPEC_01_Triage_Runtime.md](file:///c:/lbyier/code_repo/knowledge-integration/Langgraph/docs/spec/components-incident_triage/SPEC_01_Triage_Runtime.md) | 六阶段运行时契约 + 4 条启动期不变量（已 `deprecated`） |
| [SPEC_02_Taxonomy_Evolution.md](file:///c:/lbyier/code_repo/knowledge-integration/Langgraph/docs/spec/components-incident_triage/SPEC_02_Taxonomy_Evolution.md) | `10_inbox ↔ 20_wiki` 自演进闭环 + `evolution_meta` 契约 |
| [incident_triage SPEC v2.0.0.md](file:///c:/lbyier/code_repo/knowledge-integration/Langgraph/docs/spec/components-incident_triage/incident_triage%20SPEC%20v2.0.0.md) | 现行版本：C1–C12 形式化约束 + 三组桥接协议 |
| [init_wiki_dirs.py](file:///c:/lbyier/code_repo/knowledge-integration/Langgraph/docs/spec/components-incident_triage/scripts/init_wiki_dirs.py) | 3 帧 + `noise_pool` + `relations` + `co_occurrence` 冷启动实体（17 条 LU） |

#### 2.5.1 实测基线（本次真实执行，非文档推断）

以 `init_wiki_dirs.py` 的三份 YAML 字符串为输入，`yaml.safe_load` 后逐条校验：

| 检查 | 结果 |
|:--|:--|
| **T0** 正则可编译性（python → yaml → regex 三层转义链） | ✅ 全通过，**0 条**不可编译 |
| **T1** C5 高低区分度互斥 `H ∩ L = ∅` | ✅ 无冲突 |
| **T2** C7 噪声隔离 `N ∩ H = ∅ ∧ N ∩ L = ∅` | ✅ 无冲突 |
| C1 `frame_id` 唯一 / C3 LU 跨帧单射 | ✅ 3 帧互异；17 条 pattern 零重复（build 13 / concurrency 2 / resource 2） |
| `quick_fill` 槽位名 ∈ FE ∧ 值 ∈ `enum` | ✅ 零违规（含 `context_overrides.fill`） |
| `core_elements.required` 均带 `default` | ✅ 无缺口 |
| C2 / C10 共现词元 ⊆ `noise_pool` | ✅ 全部命中 |
| C11 `default_core_fill` 槽位 ∈ target frame 的 core | ✅ |
| C12 剪枝图无环 | ✅ 当前 3 条边无环（但见 P0-②：**查的不是同一张图**） |

**这批绿是骨架的真实价值**：它证明了「FE + 枚举 + 单射 + DAG」这套约束**在本仓数据上是可以零违规落地的**，不是纸面设计。§2.3 的白名单约束应当直接升级为可编译断言。

#### 2.5.1b 动态冒烟实测（`corpora/20_wiki/` 真实文件驱动）

直接加载磁盘上的 6 份 YAML，按 [SPEC_01 阶段 1–4](file:///c:/lbyier/code_repo/knowledge-integration/Langgraph/docs/spec/components-incident_triage/SPEC_01_Triage_Runtime.md#L130-L159) 实现最小流水线，喂 4 段样例日志：

| 场景 | 期望 | 实测 | 判定 |
|:--|:--|:--|:--|
| **S1b** 磁盘满 + 链接失败 | 剪掉下游，锁 `COMPUTE_RESOURCE` | 候选 2 帧 → 剔除 `BUILD_DEPENDENCY` → 锁 `COMPUTE_RESOURCE` / `Disk_Space_Full` | ✅ 剪枝通路正确 |
| **S1b** 同上但 `status` 生效 | 同上 | 只剩 1 帧候选 → 锁 `BUILD_DEPENDENCY`（**根因丢失**） | 🔴 P1-④ 实证 |
| **S2** 缺库 + `x86` 上下文 | `context_overrides` 覆写为 `Arch_Mismatch` | 覆写生效（`Artifact_Missing` → `Arch_Mismatch`） | ✅ 但见 P1-⑨ |
| **S1** OOM 级联 + 链接失败 | 锁 `COMPUTE_RESOURCE` / `Memory_OOM` | 共现规则 `co_oom_killed` **命中却被丢弃** → 锁下游症状 `BUILD_DEPENDENCY` | 🔴 P0-⑧ |
| **S1** 同上，共现命中即并入候选 | 同上 | 锁 `COMPUTE_RESOURCE` / `Memory_OOM` | ✅ 修法有效 |

**P0-⑧ 的根因不是数据缺失，是结构性**：

```
含 OOM / Killed 语义的高区分度 LU : 无
OOM 的唯一进入路径             : co_occurrence 规则 co_oom_killed（低区分度组合）
该路径的触发条件               : active_frames == 0
级联场景的实际情况              : active_frames >= 1（症状帧先命中）
⇒ 上游根因的证据必然被丢弃
```

**这是「日志根因定位」域特有的结构性缺陷，不是通用规律。** 该域存在因果级联：上游根因表现为 `Killed` / `exit 137` / `Out of memory`（全是低区分度），下游症状表现为 `cannot find -l...`（高区分度）。因此「高区分度优先、共现仅兜底」的单一门控在该域会**系统性偏向症状**。

**但它仍值得记录**：它给出了一条通用设计教训——**任何「A 通道命中就关闭 B 通道」的互斥门控，都会让 B 通道携带的独有证据被静默丢弃**。code-kb 的对应场景不是因果级联，而是 P1-⑨ 的「高区分度 LU 命中后，低区分度修饰词仍必须能覆写槽位」。所以本 SPEC 吸收的是这条**门控设计教训**，不是 `co_occurrence` 这套日志路由。

#### 2.5.2 九条发现（按 A / B / C 三类处置）

| # | 级别 | 一句话 | 实测状态 |
|:--|:--|:--|:--|
| P0-① | 阻断 | 初始化脚本**无条件覆写**正式词典，重跑即清空人工合入 | 🔴 复现（真实执行） |
| P0-② | 阻断 | **校验的图与剪枝用的图不是同一张**，`Precedes` 成环不会被发现 | 🔴 复现（2 边 vs 3 边） |
| P0-③ | 阻断 | `frame_id` / 文件名 / `target_relpath` **三个标识互不绑定**，`__` 前缀寻址实际不可用 | 🔴 复现（3/3 不匹配） |
| P1-④ | 高 | 四个**声明了但无人消费**的字段（`status` / `weight` / `Inherits` / LU 权重） | 🔴 复现（过滤后边数 3→0） |
| P1-⑤ | 高 | 合入后 **L1 无 L2 反向指针**，正式词典不可审计 | 🔴 复现（0/17） |
| P1-⑥ | 高 | `<sig>` 归一化算法未定义，同义提案**永不收敛**、`sample_size` 永不达阈值 | 🔴 复现（3 组样例） |
| P2-⑦ | 中 | 同一目录**两个名字**（`frames/` vs `issues_categorize/`） | 🔴 复现（文档三处不一致） |
| **P0-⑧** | **阻断** | **共现降级被 `active_frames == 0` 门控** → 级联中上游根因不可达 | 🔴 复现（动态冒烟 S1） |
| **P1-⑨** | **高** | `context_overrides` / `co_occurrence.default_core_fill` **在阶段 4 无通路** | 🔴 复现（动态冒烟 S1/S2） |

> P0-⑧ / P1-⑨ 由**动态冒烟**（§2.5.1b）发现，静态校验查不出来——它们不是 schema 违规，而是**流水线通路缺失**。

**分级裁决：这 9 条不是同一类问题，处置完全不同。**

| 类别 | 补丁 | 落在 code-kb 主进度关键路径？ | 处置 |
|:--|:--|:--|:--|
| **A. schema 不变量** | P0-② 三合一查环 · P0-③ 标识绑定 · P1-④ 字段消费 · P1-⑤ provenance 反指 | ✅ **是**：R7 反链依赖无环、框架寻址依赖标识绑定、读放大判定依赖指针可回指 | **写成 code-kb 框架网准入校验器** |
| **B. 设计反例** | P0-⑧ 共现门控 · P1-⑨ 槽位覆写无通路 | ⚠️ **部分**：P1-⑨ 的「一词多框架」在 code-kb 同样存在；P0-⑧ 是日志域特有 | **只把规则写进 code-kb 运行时设计，不改 `incident_triage`** |
| **C. 与本主进度无关** | P0-① 初始化覆写 · P1-⑥ sig 归一化 · P2-⑦ 目录双名 | ❌ **否**：只影响 `incident_triage` 自身的初始化与合入流程，而 code-kb 用手工标注 | **不管** |

**为什么 P0-⑧ 归 B 而不归 A**：日志域存在「因果级联 + 上游证据天然更弱」的结构（OOM 表现为 `Killed`，编译失败表现为 `cannot find -l...`）。code-kb 的框架激活是**静态映射**（任务描述 / 代码片段 → 框架），**不存在因果级联**，因此该缺陷的触发条件在 code-kb 中不成立。

**为什么 P1-⑨ 仍要吸收**：它的**通用形态**——「低区分度修饰词必须能覆写高区分度 LU 的槽位值，且优先级高于 `quick_fill`」——在 code-kb 里依然成立，因为「一词多框架」正是 §5 风险 3（「生成」同时激活 `Text_creation` 与 `Creating`）。丢弃它就等于退回 §6.1 的二分搜索。

---

**P0-① 初始化脚本覆写正式词典**

位置：[init_wiki_dirs.py:L560-L575](file:///c:/lbyier/code_repo/knowledge-integration/Langgraph/docs/spec/components-incident_triage/scripts/init_wiki_dirs.py#L560-L575)，`target.write_text(content, ...)` **无 `exists()` 判断**。

实测（临时目录真实执行）：

```
人工追加 lu_human_merged  → 含该 LU : True
二次调用 init_wiki_tree()  → 含该 LU : False
文件被还原为冷启动模板     → before == after : True
```

`20_wiki` 的定义是「正式权威词典、对内核只读、接收人工合入」。此脚本在活库上重跑一次，人工合入的 LU **全部丢失**。这不是理论风险，是代码唯一路径。

修法：`if target.exists() and not force: continue`，或默认写入 `20_wiki/.templates/`。

---

**P0-② 被剪枝的图从未被验证无环**

| | 边类型 | 边数 | 有环 | 用在哪 |
|:--|:--|:--|:--|:--|
| 校验图 | `Causative ∪ Inherits` | 2 | False | [SPEC_01 约束4](file:///c:/lbyier/code_repo/knowledge-integration/Langgraph/docs/spec/components-incident_triage/SPEC_01_Triage_Runtime.md#L118-L118) |
| 剪枝图 | `Causative ∪ Precedes` | 3 | False | [阶段 3](file:///c:/lbyier/code_repo/knowledge-integration/Langgraph/docs/spec/components-incident_triage/SPEC_01_Triage_Runtime.md#L146-L152) |

`同一张图? False`。校验图里 `Inherits` 从不出现在剪枝算法中，剪枝图里 `Precedes` 从不被查环。当前无环**纯属数据量小**；一旦 `Precedes` 成环（A 阶段先于 B、B 阶段先于 A，是极常见的建模误写），剪枝结果取决于遍历顺序 → **直接违反 C4「首现行号确定性」**。

修法：环检测跑 `Causative ∪ Precedes ∪ Inherits`（三合一），剪枝只走 `Causative ∪ Precedes`。

---

**P0-③ 三个标识互不绑定，`__` 前缀寻址不可用**

```
frame_id        : BUILD_DEPENDENCY_CONFLICT
文件名          : build_dependency.yaml              ← stem.upper() = BUILD_DEPENDENCY
提案 target_relpath: "issues_categorize/build_dependency.yaml"   ← 第三处再写一遍
```

实测 3/3 不匹配，且 `code_concurrency.yaml → CODE_LOGIC_CONCURRENCY_DEFECT` **连前缀都不是**（`CODE_LOGIC_` 凭空多出）。后果是三重的：

1. C1 只校验 `frame_id` 唯一、C12 只校验端点 ∈ P → **写错 `frame_id` 而文件名写对时全绿**，`relations` 指向不存在的框架，剪枝静默失效（R4 的同一形态）；
2. `SPEC_02` 的 `<problem_type>__<sig>.yaml` 归并契约要求「按 `__` 前缀定位 `20_wiki/issues_categorize/<stem>.yaml`」——但 `problem_type` 是 `frame_id`，stem 与它不相等，**定位不到**：要么新建一份重复的 frame 文件，要么静默失败；
3. 自演进闭环因此无法合入，`evolution_meta.stage` 永远停在 `release`。

修法（零数据变更）：文件名改为 `frame_id.lower()`（`build_dependency_conflict.yaml` / `code_logic_concurrency_defect.yaml` / `compute_resource_bottleneck.yaml`），并新增不变量 **`frame_id == stem(filename).upper()`**，提案侧 `target_relpath` 的 stem 必须同源。一条断言消掉两个标识。

---

**P1-④ 四个声明了但无人消费的字段**

| 字段 | 声明处 | 实测 | 风险 |
|:--|:--|:--|:--|
| `status: active\|draft` | 每份 frame | 3 帧中 **2 帧为 `draft`**，却带完整真实 LU | 若按 `==active` 过滤 → 2/3 词典静默失效；若不过滤 → 字段是死的 |
| `relations.weight` | `relations.yaml` | 全量存在，剪枝只做可达性判断 | 权重无消费者 |
| `Inherits` | `relations.yaml` 注释承诺「子框架继承父框架 Core 槽位」 | **边数 = 0**，无 loader 实现 | 声明空转 |
| 「按命中 LU 权重排序」 | [阶段 3](file:///c:/lbyier/code_repo/knowledge-integration/Langgraph/docs/spec/components-incident_triage/SPEC_01_Triage_Runtime.md#L150-L152) | `lexical_units` **无 `weight` 字段** | 算法依赖不存在的字段 → 实现者只能自编规则 → **不可复算** |

**最危险的实测结果**：按 `status == active` 过滤后，剪枝图边数 **3 → 0**（3 条边全部涉及 `draft` 端点）。也就是说 `status` 一旦被真正消费，**拓扑剪枝能力归零**，而 R7「宽度 = 反链」的前提正是这张图。

修法：① `status` 写明运行期语义（建议 `draft` 帧的 LU 只进 `candidates`，不进 `active_frames`，且 `relations` 端点必须 `active`）；② `relations.weight` 要么接入剪枝优先级，要么从 schema 删除；③ 删除「按 LU 权重排序」措辞，统一为 v2.0 的 C4 `(first_seen_line, problem_type)` 升序（**两套排序规则并存 = R4 的同一形态**）；④ `Inherits` 要么实现槽位继承，要么标为 `reserved`。

---

**P1-⑤ 合入后 L2 证据断链**

`SPEC_02` 明确「`evidence/` 仅存在于 inbox，不合入 `20_wiki`」——这个决定是对的（对应本 SPEC 硬约束①：证据不可压，只留指针）。但**没有反向指针**：

```
含 provenance 的 LU : 0 / 17
```

正式词典回答不了「这条 pattern 来自哪条日志、哪次审批、置信度多少」，只能靠 `__<sig>` 文件名哈希反推。这恰好是 §0.3 三层结构里 **L1 必须带 L2 指针**的要求，是骨架唯一缺失的一环。

修法：合入时给每条 LU 注入 `provenance: {proposal_id, merged_at, approver, evidence_ref}`。

---

**P1-⑥ `<sig>` 归一化未定义 → 自演进闭环不收敛**

`SPEC_02` 只说「计算归一化哈希」，v2.0 说 `<6位哈希>`，**都没给归一化规则**。实测三组：

| 样例 | 朴素哈希 | trim + 折叠空白 + casefold | 结论 |
|:--|:--|:--|:--|
| `GLIBC_.* not found` vs `glibc_.*  not found` | 异 | **同**（`4dab93`） | 归一化可救 |
| `cannot find -l.*` vs `cannot find -l .*` | 异 | **异** | 空格是语义的一部分，归一化救不了 |
| `\d+\.\d+` vs `[0-9]+.[0-9]+` | 异 | **异** | **正则等价不可判定** |

后果：两条语义相同的提案落到两个文件，`sample_size` 各记 1，**永远达不到晋升阈值**。闭环看起来在跑，实际不收敛——这是「同一事实两套约定」在自演进路径上的版本。

修法：① 明确定义归一化（trim + 折叠内部空白 + casefold + 转义规范化）作为第一道；② 承认「不同 sig ≠ 不同语义」，对归一化后仍不等者进入**人工待审队列**，不做自动合并（正则等价不可判定，自动合并必然误合）。

---

**P2-⑦ 同一目录两个名字**

| 出处 | 目录名 |
|:--|:--|
| [SPEC_01 §2.1](file:///c:/lbyier/code_repo/knowledge-integration/Langgraph/docs/spec/components-incident_triage/SPEC_01_Triage_Runtime.md#L51-L62) | `config/taxonomy/frames/<frame_id>.yaml` |
| [init_wiki_dirs.py](file:///c:/lbyier/code_repo/knowledge-integration/Langgraph/docs/spec/components-incident_triage/scripts/init_wiki_dirs.py#L564-L571) | `issues_categorize/<stem>.yaml` |
| [v2.0 §5](file:///c:/lbyier/code_repo/knowledge-integration/Langgraph/docs/spec/components-incident_triage/incident_triage%20SPEC%20v2.0.0.md#L158-L171) | `issues_categorize/<problem_type>.yaml` |

SPEC_01/02 已标 `deprecated`（`superseded_by: v2.0.0`），实现会跟 `issues_categorize`。修法：直接删掉 SPEC_01 里的 `frames/` 措辞——**过渡期正是双约定滋生的窗口**，这也是 R4 的成因。

---

**P0-⑧ 共现降级被 `active_frames == 0` 门控 → 级联中上游根因不可达**

位置：[SPEC_01 阶段 2 分支决策](file:///c:/lbyier/code_repo/knowledge-integration/Langgraph/docs/spec/components-incident_triage/SPEC_01_Triage_Runtime.md#L137-L145)：

```
分支 2.1: len(active_frames) >= 1 → 进入阶段 3
分支 2.2: len(active_frames) == 0 → 查 co_occurrence.yaml
```

这是一个**互斥**门控：只要有任一高区分度 LU 命中，共现路径**永不执行**。

实测（S1：`cannot find -lprotobuf` + `Out of memory` + `oom-killer`）：

```
阶段2 高区分度: [('BUILD_DEPENDENCY_CONFLICT', 'lu_linker_lib_missing')]
阶段2 共现命中: ['co_oom_killed']            ← 命中了
但因 active_frames >= 1 → 共现路径被跳过   ← 证据被静默丢弃
阶段3 候选=['BUILD_DEPENDENCY_CONFLICT'] 剔除下游=[] 锁定=['BUILD_DEPENDENCY_CONFLICT']
⇒ 锁定的是下游症状，真实根因（OOM）丢失
```

改为「共现命中即并入候选」后：

```
[改动] 共现在高区分度命中后仍并入候选: ['COMPUTE_RESOURCE_BOTTLENECK']
阶段3 剔除下游=['BUILD_DEPENDENCY_CONFLICT'] 锁定=['COMPUTE_RESOURCE_BOTTLENECK']
⇒ core = {Resource_Type: Memory_OOM, Victim_Process: Compiler_Or_Test_Runner}
```

**这不是数据缺口，是结构性规律**：上游根因的表面证据天然更弱（资源耗尽 → `Killed` / `exit 137` / `Out of memory`，全是低区分度；而编译失败 → `cannot find -l...`，是高区分度）。所以「高区分度优先、共现仅兜底」的单一门控**系统性偏向症状**，而 §4「R7 宽度 = 反链」的前提恰恰是「多帧同时激活」。

修法：**取消互斥门控**——高区分度扫描与共现扫描并行执行，两者结果并入候选集，共现来源打 `via: co_occurrence` 标记（供阶段 3 剪枝与审计区分证据强度）。为防止噪声膨胀，共现并入需带上限（建议单次 ≤ 2 条，取 `sample_size` 降序）。

---

**P1-⑨ `context_overrides` 与 `co_occurrence.default_core_fill` 在阶段 4 无通路**

[SPEC_01 阶段 4 Step 4.1](file:///c:/lbyier/code_repo/knowledge-integration/Langgraph/docs/spec/components-incident_triage/SPEC_01_Triage_Runtime.md#L153-L159) 只写「合并 `LexicalUnit.quick_fill` 以及命中 `co_occurrence` 规则的 `default_core_fill`」，**从未提及 `context_overrides`**——而 schema 里它是最值钱的字段（§2.5.3）。优先级也未定义：`quick_fill` 与 `context_overrides.fill` 同时命中时谁赢。

实测两处：

1. S2（缺库 + `x86`）：按「`quick_fill` 后写」的自然顺序实现 → 覆写**被 `quick_fill` 覆盖回去**（终值 `Artifact_Missing`，期望 `Arch_Mismatch`）；把 `context_overrides` 放到 `quick_fill` **之后**才正确；
2. S1（共现作为候选来源而非主路径）：共现规则带 `default_core_fill`，但阶段 4 只从「高区分度 LU 的 `quick_fill`」取值 → core 全空，只能靠 `core_elements.*.default` 补齐（实测 `默认补齐=['Resource_Type','Victim_Process']`），**共现规则的填槽被丢弃**。

修法：把优先级写死并写进不变量——

```
context_overrides.fill  >  quick_fill  >  co_occurrence.default_core_fill  >  core_elements.*.default
```

且阶段 4 的输入必须显式包含「共现命中规则的 `default_core_fill`」，而不只是高区分度 LU 的 `quick_fill`。

#### 2.5.3 值得吸收的 6 项设计（形状 / 机制，不含域数据）

| 骨架设计 | 为什么强于本 SPEC 现有写法 |
|:--|:--|
| `noise_pool` 分 5 组（`process_exit` / `timeout_hang` / `pipeline_generic` / `memory_sanitizer` / `ambiguous_system_errors` / `context_modifiers`） | 本 SPEC 只有笼统的「低区分度 LU」。分组后可当**激活词的信息量分组**用——正是 §6.1 香农熵预算缺的载体 |
| `co_occurrence` 的**门控形态**（非其日志路由数据） | 反例价值：任何「A 命中就关 B」的互斥门控都会静默丢弃 B 的独有证据（§2.5.1b P0-⑧）。code-kb 用它约束 P1-⑨ 的槽位覆写通路，而不复用其日志词表 |
| **`context_overrides`（LU + 低区分度修饰词 → 覆写填槽）** | **骨架最值钱的一条**：「一词多框架」从「选一个框架」降维成「同一框架、不同槽位值」，搜索空间由 1,222 降为 `1 × N`。§6.1 纠结的「10 次二分」其实**根本不需要二分** |
| `10_inbox ↔ 20_wiki` 物理只读 + N→1 归并 | 是 §0.2「单一事实源 + 两个投影」的**可执行**版本：用物理只读保证单一事实源不被污染 |
| `evolution_meta`（`stage` / `confidence` / `sample_size` / `verification_report`） | §8.1「反思卡 FE 化」的现成范式，双阈值（在线 ≤ 0.50 / 晋升 ≥ 0.85）已明确。反思卡可直接借其字段形状，**不新造 schema** |
| `wiki_loader` 编译成结构化对象，而非把词典塞进 prompt 前缀 | 天然规避 §2.2 的硬约束——不会因「每框架一套模板」导致前缀缓存归零 |

#### 2.5.4 它承载不了的：一个必须看清的降维

v2.0 把 `Frame → problem_type`、`Core FE → core_fields`、`LU → patterns`、`quick_fill → convergence_rules`。**这是词汇降维，不是结构降维**——四件套全保留。但真正丢掉的是 FrameNet 最值钱的两样：

1. **Perspective（同一事件的多视角）**：`relations` 只有 `Causative / Precedes / Inherits`，**没有 Perspective**。而「买方视角 / 卖方视角」正是典型 Perspective 对（见 [交易框架感受野.md](file:///c:/lbyier/code_repo/knowledge-integration/workspace/sources/frame-net/交易框架感受野.md)）。
2. **`Inherits` 的槽位继承**：声明了语义，未实现算法（P1-④）。

**因此定位必须说清楚**：

- 这套骨架适合做**知识层第 1 层（场景分类 + 槽位填充）**，做得很干净；
- 它**不足以承载「框架关系遍历」**——关系只有因果 / 时序 / 继承三类，缺视角，而视角恰是 §0.1 理由③「可生长的场景关联」与理由④「结构性语义压缩」的来源。

这与 §0.1 的结论一致：**骨架提供了关系的容器，但容器里只有 3 种边。**

---

## 3. 物理落点：不推翻 3×4×3，只换主语

现有 vault 为 `3 生命周期 × 4 抽象粒度`，映射到框架语义近乎 1:1：

| 现有粒度 | 框架语义对应 | 变化 |
|:--|:--|:--|
| `information` | 证据指针（`path:line` + 摘要） | **不变**，只强制留指针 |
| `labeling` | **LU（激活词 + 权重）** | 主语由「标签」升为「激活词」 |
| `ontology` | **框架本体（frame + FE 集）** | 主语由「概念簇」升为「框架」 |
| `relating` | **框架关系（继承 / 子帧 / 视角 / 使用）** | 主语由「label 间关系」升为「框架间关系」 |
| `debug` / `gold` / `release` | 框架成熟度：candidate / verified / stable | **不变** |

**实施含义**：缺的不是「关系这一维」（`relating` 已存在），缺的是「关系的主语从 label 升到 frame」。因此路径是**加一层索引**，不是**换一套存储**——重构成本远低于表面估计。

---

## 4. 收益测算：框架层是 R5 五个杠杆的共同前提

| 病灶（R5 实测） | 框架层机制 | 现状 | 预期 |
|:--|:--|:--|:--|
| **R7 并发超限** | 计划宽度 = 框架 DAG 的**反链长度**（计算值，非 LLM 自选） | 7 > 6（117%） | ≤ 6 **构造性恒成立** |
| **R3 轮次超载** | `expected_rounds = k × 页数(FE 数)`（可标定） | 26.1 > 24，46% 熔断 | 分档精确，熔断 ≤ 3 |
| 规划期开销 | 计划由框架图生成，不读文档 | 77 s / 11 次 `read_doc` | ≤ 2 次 |
| 模板重读 | L0 全局骨架 | 156 次 | **0** |
| 冷启动 | L0 共享前缀 | 41/41 棒全新前缀 | 前缀共享 |
| 前缀命中率 | L0 + L1 字节稳定 | 58.7% | ≥ 80% |
| 召回偏大页 | LU 权重 + IDF | 均 9.4 KB/页 | 索引项 ~1 KB |

**核心判断**：R3 与 R7 是「规划器凭空造数」的问题。报告 5 的修法是「调参 + 加卡」（§7.2 写盘分档、§7.4 并发钳制），本质是在 LLM 自由输出上**加约束**；框架层是把自由输出换成**结构输出**。前者是补丁，后者是消因。

---

## 5. 风险与对冲（必须与目标同批写入）

| # | 风险 | 表现 | 对冲 |
|:--|:--|:--|:--|
| 1 | **粒度爆炸** | 17 项 → 200 框架，索引与 KB 等大 | MDL 约束 + 硬上限（单仓 ≤ 40 框架） |
| 2 | **激活落空** | 新场景无框架（退款 / 分账 / 账期） | `[库外·疑新]` 标注 + **两级兜底**（高区分度 LU → 词面召回），禁止静默 |
| 3 | **一词多框架** | 「生成」同时激活 `Text_creation` 与 `Creating` | Perspective 框架 + 置信阈值 + 未命中标注 |
| 4 | **压缩过头** | 指针丢失 → 重读回归 | 「对散文有损、对指针无损」写成校验规则 |
| 5 | **遍历爆炸** | 2 跳 100+ 框架 | 关系白名单（只正向三类，§2.3） |
| 6 | **自举成本** | 1,222 个 FrameNet 框架为英文通用语义，代码域需自建 | **只从 terrain_scan 已有的 5 流程 + 12 子模块（17 项）起手**，不迁移全量 |

**风险 6 的补充说明**：`FrameNet` 是通用英语语义库，代码域（`Subframe` / `Perspective` / `Uses` 在软件语义上的对应）需自建。首期**不迁移 1,222 个框架**，只做本仓约 20 个。

---

## 6. 四个未验证点的判定

### 6.1 香农熵：「百万候选 10 次二分」量级有误，但误差来源有价值

| 说法 | 正确值 |
|:--|:--|
| 「百万候选只需 10 次二分」 | ❌ 需 **log₂(1M) = 20 bit** |
| 「10 次二分」实际对应 | ✅ **log₂(1,222) ≈ 10.25**——恰为 FrameNet 全量 |
| 10 次可覆盖百万的条件 | 每次提问 **4 个结果**：4¹⁰ = 1,048,576 |

**结论方向仍成立，但用法须改**：

- 熵**不应**用于计算「提问次数」（查表成本 10 次 vs 20 次均为毫秒级，无意义）；
- 熵**应用**于计算「激活词的信息量预算」：设计 LU 表时令 `H(frame | LU)` 尽量低，即 **LU 与框架的互信息最大**；
- 真实信道有噪（「生成」同时激活 `Text_creation` 与 `Creating`，见前序实测错配），故实际提问数 **> 熵下界** → 这正是 ② 段必须有「置信度 + 未命中兜底」的原因。

### 6.2 新框架的激活词候选：可自动化，且是自迭代命门

三步方法（可脚本化）：

```
1. 新框架诞生时，从证据 harvest 可 grep 的 token：标识符 / 日志串 / 配置键 / 文件名
2. 与既有框架 LU 集求差，只保留「能区分」的（互信息增量 > 阈值）
3. 若某候选 LU 同时高权重命中已有框架 → 弃用（避免激活歧义）
```

**为何是命门**：R5 已给出反面证据——84 篇 runtime memory 落盘、`store_note` 27 次、`read_refs` 53 次（其中 `workspace_builder` 45 次），却被 **606 次原文重读**淹没（13 : 1）。**记忆写进去了，但召不回来。** 新框架若不自带激活词，建了也是死页。

### 6.3 上下文压缩：判据一句话

> **对散文有损，对指针无损。**

9.4 KB/页 → FE 表 ≈1.2 KB + `path:line` 指针，压 **8 : 1**。指针一个都不能丢，否则即制造下一轮重读。与报告 5 §7.1「引用式复述」同源。

### 6.4 CNN：类比须换——不是「更准命中」，是「池化不变性」

- CNN 的价值是**池化窗口带来的平移不变**，对应框架层 = **粒度选择**；
- 太细（一函数一框架）→ 框架数爆炸、熵高、缓存碎；太粗（一仓一框架）→ 无区分度，退化回现行分词召回；
- **定粒度的正确工具是 MDL（最小描述长度）**，不是 CNN：选使「框架网 + 证据指针」**总描述长度最小**的粒度。这同时统一了 §6.1 的香农熵与 §6.4 的粒度；
- CNN 真正可用处是 **LU 命中密度滑窗**：`score = max over window(Σ LU_weight)`，而非单 token 命中（单 token 匹配本质是 `if token in text`）。

---

## 7. 最小证伪实验（不触碰执行层）

**原则：先证伪假设，再改 ingest。**

### 7.0 冒烟：用现成 3 帧骨架跑通链路（已完成）

§2.5.1 的 9 项静态检查已在真实执行中全绿；§2.5.1b 的动态冒烟（真实 YAML 驱动，4 段样例日志）已跑通「切片 → 双路激活 → 拓扑剪枝 → 填槽」，剪枝方向与 `context_overrides` 覆写均验证正确。

**冒烟的性质要说清楚**：它是**骨架 schema 的可用性验证**，不是 code-kb 的运行时验证。它证明的是「`core_elements` / `lexical_units` / `quick_fill` / `relations` 这套形状能跑通」，而非「`incident_triage` 可以复用」。冒烟暴露的 P0-⑧ / P1-⑨ 已按 §2.5.2 分级裁决处理（P0-⑧ 不管，P1-⑨ 作为设计规则吸收）。

进入 §7.1 实战推演前，先过一道门。**前五条只看 code-kb 框架网自身，不看 `incident_triage`；第六条是运行期采样的硬前置**：

| 判据 | 通过线 | 来源 |
|:--|:--|:--|
| 三合一查环 | `Causative ∪ Precedes ∪ Inherits` 无环 | 吸收 P0-② |
| 标识绑定 | `frame_id == stem(filename).upper()`，17–20 个框架全部成立 | 吸收 P0-③ |
| 字段消费 | `status` 能过滤、`LU weight` 能排序、`Inherits` 有实现或显式声明「首期手工展开」 | 吸收 P1-④ |
| S1 传感器 | `cached_tokens` / `cache_miss` / `completion` 可采且分项和与账单误差 < 0.1% | 实战推演协议 §2（本次新增） |
| 证据反指 | 每条 LU 带 `provenance`（`path:line`），可回指 code-kb 原始文档 | 吸收 P1-⑤ |
| 槽位覆写通路 | `context_overrides` 优先级高于 `quick_fill`，且阶段 4 输入包含低区分度修饰词触发的覆写 | 吸收 P1-⑨ |

**这 6 条未全绿之前不得进入 7.1**：第 1、2 条决定 R7 反链是否可信，第 3 条决定多根并列能否消歧，第 4 条决定「读文档次数下降」是否可归因，第 5 条决定「一词多框架」是否退化为二分搜索，第 6 条决定压缩比与 token 构成项能否被测量（否则相关判据全部挂账）。

### 7.1 实战推演：移交独立协议

**本节的执行细节已整体外移到独立协议，本文件不再维护第二套判据**（硬约束 ②：禁止双份维护）：

> [SPEC-知识底座实战推演协议.md](file:///c:/lbyier/code_repo/knowledge-integration/Langgraph/docs/spec/SPEC-知识底座实战推演协议.md)

移交的理由是 §7 原设计存在三个本文件无法自解的问题：

| 原设计 | 问题 | 协议中的处置 |
|:--|:--|:--|
| 只测 3 个判据 | 无法区分「快了」与「值不值得」 | 扩为 6 指标 + 3 独立因变量分层 + 质量三代理 |
| 只验 T1 | 底座价值在于跨任务接入，单任务无法证伪 | 新增五类事件流（使用/新增/删除/变更/晋升） |
| 未定底座边界 | 边界只能由「装不下」暴露 | 新增 `overflow` 边界日志 + 三条边界判据 |

**另有一条硬前置被协议识别出来，本文件需登记**：token 三分（`cached_tokens` / `cache_miss` / `completion`）当前**无采集代码**（全仓 py 零匹配，`SessionArchiveRecorder` 仅存 Protocol 无实现），故 §7.0 准入门需追加第 6 条：**S1 传感器通过验收**，否则压缩比与 token 构成项一律挂账。

**本文件保留的只有一句**：§7.0 五条不变量是**框架网可用性**的门，不是**收益幅度**的门；收益幅度由协议判定。

---

## 8. 分期实施（与原始顺序不同，理由见 §8.1）

| 批次 | 内容 | 排序理由 |
|:--|:--|:--|
| **第 0 批** | **准入校验器 + S1 传感器**（前五条不变量吸收 P0-②③ / P1-④⑤⑨；第六条为 token 三分采集，见实战推演协议 §2，§7.0） | §7.0 的准入门。**不修 `incident_triage` 的脚本**——它的 P0-① / P1-⑥ / P2-⑦ 与本主进度无关（§2.5.2 分级裁决 C 类） |
| **第 1 批** | **反思卡 FE 化**（复用 `evolution_meta` 字段形状 + §2.5 的 `core_elements` 契约，不新造 schema） | 投入最小、证据最硬（见 §8.1） |
| 第 2 批 | 规划期框架图（修 R3 / R7） | 收益最大，且可先证伪（§7） |
| 第 3 批 | L0 骨架前缀（修模板重读 / 冷启动） | 独立可做，不依赖框架网 |
| 第 4 批 | 召回层替换（修 R2 上游） | 依赖 LU 表 |
| 第 5 批 | ingest 侧框架化 | 最贵，须等前四项验证 |

### 8.1 为什么第 1 批是反思卡

报告 5 §2.3 / §4.3 的三处口径缺陷（R4 / R5 / R6）本质全是「**FE 未定义、无类型约束**」。这不是语义问题，是 schema 问题。框架化的第一个真实收益不是「更懂语义」，而是「**schema 终于有地方写约束**」：

```yaml
# 反思卡作为 frame：FE 一写，R4/R5/R6 全部变成类型错误
frame: BudgetCard
fe:
  - name: task_type_key      coreType: Core        type: enum   # 分隔符只能一种，生成/解析共用常量
  - name: max_worker_rounds  coreType: Core        type: int    # 禁 legacy 别名
  - name: max_step_relays    coreType: Core        type: int    min: 1  max: 3   # 单步语义，非会话累计
  - name: derived_from_session coreType: Peripheral              # 溯源必填
```

**这三个 bug 可用 20 行 yaml + 一个校验函数即修，且立刻可测。这是整条路线中唯一「今天动手、明天就能拿到真实反馈」的部分。**

---

## 9. 待决问题（阻塞项）

| # | 问题 | 影响 |
|:--|:--|:--|
| Q1 | 双轨的**投影优先级**：`code-kb` 与 `knowledge_vault` 谁为主、谁为投影？ | 决定 §3 的落点归属，不定则方案摇摆 |
| Q2 | 首期框架数上限取 **20**（terrain_scan 的 5 流程 + 12 子模块 = 17 项）还是 **40**？ | 决定 MDL 约束的阈值与 §7 实验规模 |
| Q3 | `frame_index.md` 是「保持人类表格 + 另出 `frame_index.yaml`」，还是「直接改为 yaml」？ | 决定是否引入双份维护（与硬约束 ② 冲突） |
| Q4 | `expected_rounds = k × 页数` 的 `k` 初值如何标定（用 R5 的 26.1 轮 / 单步平均页数反推，还是留空待测）？ | 决定 R3 能否在首期生效 |
| Q5 | `issues_categorize/<stem>` 与 `frame_id` 的绑定方式：**文件改名到 `frame_id.lower()`**，还是**新增 `frame_id → relpath` 注册表**？ | 决定 §2.5 P0-③ 的修法，进而决定 `__` 前缀寻址与自演进闭环能否合入 |

---

## 附录 A：术语与证据索引

| 术语 | 定义 | 来源 |
|:--|:--|:--|
| Frame | 语义框架：一组参与者角色与场景结构 | FrameNet v17，`frame_index.md`（1,222 个） |
| FE | Frame Element：框架内的槽位 | 同上 |
| `coreType` | FE 身份：Core / Peripheral / Extra-Thematic / Core-Unexpressed | 同上 |
| LU | Lexical Unit：能激活该框架的词元 | FrameNet，本项目待自建 |
| Perspective 框架 | 对同一事件的不同视角（买 / 卖 / 收 / 付） | `Commerce_*` 家族实证 |
| R2 / R3 / R7 | 读放大 / 轮次超载 / 并发超限 | 报告 5 §0.3 |
| L0 / L1 / L2 | 全局骨架 / 框架槽位表 / 证据指针 | 本 SPEC §2.2 |

| 证据文件 | 用途 |
|:--|:--|
| `docs/reports/长程任务分析报告5.md` | R2/R3/R7/R10 与 Token 口径基线 |
| `workspace/data/logs/sessions/sess_r5_20261217.log` | 7,650 行行为实测 |
| `components/internal_knowledge/storage/local_markdown_storage.py:286-305` | 现行召回打分公式 |
| `workspace/knowledge_vault/loomis-spatial-vault/*/README.md` | 3×4×3 拓扑与权限边界 |
| `workspace/sources/frame-net/frame_index.md` | 1,222 个框架索引 |
| `workspace/sources/frame-net/交易框架感受野.md` | FE 最小完备性 / Perspective 实证 |
