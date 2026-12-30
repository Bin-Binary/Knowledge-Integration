# Knowledge Engine (框架语义自演化知识底座)

`knowledge_engine` 是一个基于 **框架语义学（Frame Semantics / FrameNet）** 的双引擎自演化知识底座组件。它将非结构化业务语料转化为**高密度、消解指代歧义的结构化事件实例**与**持续演进的概念语义帧本体**，为上层意图识别、任务规划与场景代理提供低上下文消耗（Context-Efficient）、越用越聪明的领域记忆支撑。


**场景定位**

* **别用知识图谱存通用百科**：大模型预训练知识已经覆盖了全人类常识，拿 FrameNet 存通用知识是自寻死路。
* **存，私有因果状态机 + 参数模具**：在做垂直领域专家系统 / 自动化 Agent（例如一个能一步步指导新手纠偏的 AI 绘画教练，或自动执行复杂排障的运维 Agent）时，大模型本身虽然懂常识，但它每次推理的步长、检查项和参数规范是随机漂移的。
  大模型提供通用智力，你的底座提供确定性的执行轨道和可复用的结构化经验参数

---

## 一、 核心架构理念

1. **读写分离与三层数据隔离**
   * **词表层 (`lexicon/`)**：维护多词表达（`mwes.json`）与活跃词元词典（`lus.json`），支持高频命中直推与运行态热缓存，逐步降低对大模型的推理依赖。
   * **框架本体层 (`frames/*.json`)**：定义概念场景、核心/外围角色槽位（Core / Peripheral FEs）以及 8 种标准主动正向框架关系；加载时在内存中自动推导反向镜像关系，实现 O(1) 双向图谱查询。
   * **实例图谱层 (`instances/<frame_name>.jsonl`)**：按锁定框架分桶、Append-Only 落盘结构化标注记录（含显性原文跨度与前文滑窗共指消解后的标准实体名）。

2. **双态代谢生命周期（越用越聪明、自我净化）**
   * **观察期转正 (`auto_learned` → `verified`)**：动态新建或裂变派生的框架初始处于 `auto_learned` 观察期，经多次独立语料交叉验证（`hit_count >= promotion_threshold`）后由后台队列自动晋升为 `verified`。
   * **僵尸惰性淘汰 (`auto_learned` → `deprecated`)**：一次性噪音或模型幻觉产生的未复现条目，超过 `zombie_ttl_days` 后在启动加载阶段自动惰性清理。

3. **极致去耦的原子能力组件库（无内部硬编码编排）**
   * 引擎内部不强行绑定业务工作流，而是将上下游拆分为完全独立、互不感知的**无状态原子能力执行器**，由外层图编排（LangGraph）或确定性 Agent 自由组合调度。
   * 所有大模型推理与存储依赖均通过 `typing.Protocol`（依赖倒置）注入，不耦合任何特定 LLM SDK。

---

## 二、 目录结构全景

```text
knowledge_engine/
├── __init__.py                      # 顶层门面：统一导出配置、仓储与全部读写原子能力
├── config/                          # 统一配置中心（纯 JSON 数据 + Pydantic 解析器）
│   ├── __init__.py
│   ├── schema.py                    # EngineConfig 及分包配置模型（Storage/Lifecycle/NLP/LLM）
│   └── default.json                 # 模块级持久化配置文件
├── scripts/                         # 离线运维脚本三件套
│   ├── init_workspace.py            # 1. 初始化业务数据工作空间目录与安全标记
│   ├── seed_framenet.py             # 2. 导入本地 framenet_v17 原生种子框架
│   └── configure_engine.py          # 3. 一键生成或增量修改 config/default.json
├── infrastructure/                  # 零领域耦合持久化基础设施（纯 dict 进出）
│   └── repositories/
│       ├── json_lexicon_repo.py     # MWE / LU 词表仓储（线程安全 + 异步队列落盘）
│       ├── json_frame_repo.py       # Frame 本体仓储（内存三索引：主索引 + LU倒排 + 反向关系）
│       └── jsonl_instance_repo.py   # Instance 实例仓储（按帧分桶 Append-Only + 倒序检索）
├── trigger_extractor/               # 上游能力组件：词法句法分析、MWE 合并与激活词筛选
│   ├── domain/
│   │   ├── models.py                # Token, CharSpan, CandidateUnit, TargetLU, ExtractionTask
│   │   └── protocols.py             # SyntacticParser, MWEJudge, MWEMerger, LUJudge, LUFilter...
│   └── steps/
│       ├── parsing/                 # HanLPSyntacticParser / SpacySyntacticParser
│       ├── mwe/                     # HybridMWEMerger（连续动补 + 非连续轻动词合并）
│       ├── filtering/               # HybridLUFilter（批内去重 + 热缓存 + 物理实体剔除）
│       └── dispatching/             # DirectTaskDispatcher（生成单任务隔离单元）
├── frame_resolver/                  # 下游能力组件：语义消歧、本体演化、二阶段提交与双向查询
│   ├── adapters.py                  # 仓储防腐适配器（RawStore dict <-> 强类型 Domain Model）
│   ├── domain/
│   │   ├── models.py                # FrameObj, InstanceRecord, TaskSkeleton, DiffusedFrameContext...
│   │   └── protocols.py             # FrameProvider, FrameUpdater, InstanceWriter/Reader, AI SPI...
│   ├── routing/
│   │   └── candidate_router.py      # [原子能力 1] CandidateRouter（路由查询与骨架半实例化）
│   ├── resolution/
│   │   ├── disambiguator.py         # [原子能力 2] FrameDisambiguator（语境消歧与冲突检测）
│   │   ├── splitter.py              # [原子能力 3] FrameSplitter（结构冲突裂变派生子帧）
│   │   └── synthesizer.py           # [原子能力 4] FrameSynthesizer（冷启动概念归纳建帧）
│   ├── commitment/
│   │   └── instance_committer.py    # [原子能力 5] InstanceCommitter（槽位共指水合 + 原子提交）
│   └── query/
│       ├── topology_explorer.py     # [读侧能力 1] FrameTopologyExplorer（双向拓扑与前缀扩散）
│       └── instance_retriever.py    # [读侧能力 2] InstanceRetriever（历史高密度实例召回）
└── examples/
    └── run_frame_resolver_demo.py   # 端到端全链路异步验证示例
```

---

## 三、 快速开始与运维脚本（CLI）

### 1. 初始化业务数据工作空间
在指定目录创建隔离的数据归档结构（自动生成安全保护标记 `.ke_workspace.json`）：
```powershell
python .\scripts\init_workspace.py -w "D:\(\path\to\your_workspace\)"
```

### 2. 一键配置引擎参数 (`config/default.json`)
支持首次写入及后续局部增量修改（自动校验目标工作空间合法性）：
```powershell
# 绑定工作空间
python .\scripts\configure_engine.py -w "D:\(\path\to\your_workspace\)"

# 调整生命周期阈值与前文滑窗句数
python .\scripts\configure_engine.py --promotion-threshold 3 --zombie-ttl-days 30 --window-size 2

# 查看当前生效配置
python .\scripts\configure_engine.py --show
```

### 3. 导入 FrameNet v17 种子框架（可选）

* **关键字表聚类去重，防骨架过细**: 先让AI根据历史语料按照*语义等价类*,归并成N个核心基元关键字，同时保留同义词，比如:
   * **产物获取类**: （下载.v、拉取.v、取包.v、artget.v）
   * **构建编译类**: （构建.v、编译.v、打包.v）
   * **文件操作类**: （复制.v、cp.v、移动.v、mv.v）

   * **提示词**：
   ```markdown
      ### 目标与算子
      执行**词法归一化（Lexical Normalization）**与**宏原语等价类划分（Macro-Primitive Equivalence Partitioning）**。读取 `tmp_corpora.txt`，输出高内聚、低碎片化的**正交基元关键字表**至 `./orthogonal_primitive_keyword_table.md`。

      ### 核心约束
      1. **宏原语粒度锁定（Macro-Granularity Lock）**：严格控制在 **8–10 个**领域宏动作原语内。禁止按微观增删改（CRUD）拆分同类操作（例如：代码的新增、修改、删除必须统一归并至 `Code_Patch`）。
      2. **状态转移语义定义（State-Transition Semantics）**：每条 `Operational_Semantics` 必须显式包含 `状态转移（Pre-State → Post-State）` 与 `副作用（Side-Effect）`，作为基元间正交互斥（Mutually Exclusive）的判定依据。
      3. **字节级无损映射（Byte-Exact Lossless Aliasing）**：全量遍历 `tmp_corpora.txt`，将 100% 原始词项原封不动（严禁增删空格或下划线）归入对应 `Alias_Set`。

      ### Few-Shot 映射范式
      - `Artifact_Fetch` | 从远端读取字节流落盘（状态转移：远端只读 → 本地存在；副作用：磁盘写入） | `{下载.v, 拉取.v, 取包.v, artget.v}`
      - `Code_Patch` | 修改源码/脚本文本以修复缺陷（状态转移：缺陷代码 → 修复代码；副作用：改变源码语义） | `{修复.v, 修改.v, 新增.v, 删除误加.v}`

      ### 输出与落盘规范
      - **目标文件**：`./orthogonal_primitive_keyword_table.md`（仅写入纯 Markdown 表格，零开场白、零附加校验表与解释段落）。
      - **表头 Schema**：`| Primitive_ID | Operational_Semantics | Alias_Set |`
      - **终端回显**：落盘完成后，仅输出基元总数、覆盖词项总数及命令锚点。

      ### 输入源
      - 文件路径：`tmp_corpora.txt`

   ```

* **关键字表和framenet_v17语义交集，获取原生框架种子名**: 让AI根据关键字表和原生框架索引做语义匹配，获取框架名称

      * **提示词**：
      ```markdown
         ### 目标与算子
         执行**本体对齐（Ontology Alignment）**与**集合交集运算（Set Intersection）**。将**正交基元关键字表**与 `frame_index.md` 中的 **FrameNet v1.7** 框架进行匹配，输出命中框架的 CLI 参数序列。

         ### 执行约束
         1. **外存分段检索（Out-of-Core Grep Retrieval）**：禁止全量读取 `frame_index.md`。使用 `grep` / `Select-String` 按行首正则（`^\|(CandidateA|CandidateB)\|`）检索候选子集。
         2. **词法上位扩展（Hypernym Bridging）**：将工程动词扩展为英语抽象上位词进行检索（例：`解压` $\rightarrow$ `Emptying`；`修改` $\rightarrow$ `Cause_change`；`配置` $\rightarrow$ `Adjusting`；`校验` $\rightarrow$ `Operational_testing`）。
         3. **一对一排他消歧（1:1 Winner-Take-All Disambiguation）**：**每个本地基元最多输出 1 个最精确的原生框架**。严禁同时召回具有父子继承关系的框架（如保留 `Building` 则必须剔除 `Creating`）或近义重叠框架（如 `Getting` 与 `Importing`/`Transfer` 互斥）。
         4. **动作语义边界与 OOV 丢弃（Action Boundary & Drop OOV）**：仅保留实际改变系统/文件/代码状态的工程执行框架；纯人工管理或流程分诊基元（如转派、豁免）一律判定为 OOV 直接丢弃。

         ### Few-Shot 范式
         - **输入基元**：`Build_Compile` (`{构建.v, 编译.v, 打包.v}`) $\rightarrow$ **命中锚点**：`Building`

         ### 输出规范
         - **标准输出（STDOUT）**：仅输出空格分隔的原生框架名字符串（例：`Getting Building Placing`），零解释文本，直接适配 `seed_framenet.py --frames`。
         - **末尾锚点**：换行输出本次沉淀的命令锚点。

         ### 输入数据
         1. 正交基元关键字表：`[粘贴数据]`
         2. 索引文件路径：`[实际路径]`

      ```

* **使用脚本生成种子**: 从本地已下载的 `framenet_v17` 物理目录解析导入通用英文/跨语言核心种子框架（`status="verified"`）：
```powershell
python .\scripts\seed_framenet.py -w "D:\(\path\to\your_workspace\)" -f "D:\datasets\framenet_v17" --frames Creating Causation Deciding Finding_out
```      
---

## 四、 核心工作流与原子能力说明

### 1. 写侧沉淀流水线（非结构化语料 → 知识图谱）
由外层异步编排（如 `KnowledgeIngestionAgent`）依次调度以下原子组件：

1. **词法与触发词提取 (`trigger_extractor`)**
   * `HanLPSyntacticParser` / `SpacySyntacticParser`：切分单句并提取 UPOS 词性与依存句法树（建议通过 `asyncio.to_thread` 隔离 CPU 计算阻塞）。
   * `HybridMWEMerger`：识别连续动补结构（如“勾勒出”）与非连续轻动词结构（如“进行……旋转”）。
   * `HybridLUFilter`：批内去重未知词，结合 `LUJudge` 剔除纯物理实体与虚词，输出标准化激活词（如 `旋转.v`）。
2. **路由与半实例化 (`CandidateRouter`)**
   * 查询内存 `LU 倒排索引`，生成处于 `Created` 状态的 `TaskSkeleton`（携带前文滑窗 `prev_sentences`）。
3. **语义决策与本体演化 (`resolution/`)**
   * **命中候选帧**：调用 `FrameDisambiguator` 执行语境消歧；若匹配成功（`MATCHED`）直接锁定框架；若发生核心槽位、体貌或前提冲突（`FISSION_REQUIRED`），转交 `FrameSplitter` 裂变派生新子帧并热更新内存三索引。
   * **未命中候选帧**：转交 `FrameSynthesizer` 执行冷启动归纳建帧（若判定为无意义噪音则返回 `None` 熔断丢弃）。
4. **二阶段水合与提交 (`InstanceCommitter`)**
   * 对照锁定框架的 `Core / Peripheral FEs`，结合前文滑窗完成显性跨度抽取与共指实体还原（`resolved_entity`），追加绑定新词元、累加 `hit_count` 并将 `InstanceRecord` 原子落盘。

---

### 2. 读侧查询与运行期前缀扩散 (`frame_resolver/query/`)

面向**意图识别、任务规划（Planner）与场景代理**提供高密度的只读知识召回：

* **`FrameTopologyExplorer.diffuse_prefix(frame_name)`**：按以下 8 种框架关系扩散策略输出精简的 `DiffusedFrameContext`（大幅压缩上层 Agent 上下文体积）：

| 主动正向关系（入库存储） | 内存反向镜像（自动推导，不存盘） | 运行期扩散策略 |
| :--- | :--- | :--- |
| **`Inherits from`** | `Is Inherited by` | **强扩散**：向上合并父框架定义与必须填充的 `Core FEs` 约束 |
| **`Uses`** | `Is Used by` | **强扩散**：带出执行依赖的前置背景约束 |
| **`Perspective on`** | `Is Perspectivized in` | **强扩散**：对齐中性背景场景定义 |
| **`Subframe of`** | `Has Subframe(s)` | **中扩散**：带出所属宏观流程全景或包含的子阶段 |
| **`Precedes`** | `Is Preceded by` | **时序扩散**：提示下一步预期动作及前置依赖步骤 |
| **`Is Causative of`** | *(无对称反向)* | **因果扩散**：提示动作触发的后置状态框架 |
| **`Is Inchoative of`** | *(无对称反向)* | **状态扩散**：关联目标稳态约束 |
| **`See also`** | *(对称弱关联)* | **严格隔离**：仅在 `get_full_topology()` 对比展示，**严禁参与自动扩散** |

* **`InstanceRetriever.retrieve_by_frame(frame_name, entity_filter=...)`**：按框架名倒序召回历史已消解代词的 `InstanceRecord`，供场景代理作为 Few-Shot 案例或事实依据。

---

## 五、 宿主系统集成规范

1. **LLM 依赖注入**：宿主侧通过构造函数属性注入实现了 `StructuredLLMProtocol`（内部封装 `ResilientChatModel`）的适配器，使知识底座自动享受输入控制字符清洗、结构化 JSON 自愈、备用模型容灾与 Token 成本追踪。
2. **禁止直接操作数据目录**：上层业务 Agent 读写知识库必须通过仓储适配器或查询组件接口，严禁绕过接口直接修改 `frames/*.json` 或 `instances/*.jsonl`。

---

## 六、 运行端到端验证示例

```powershell
python .\examples\run_frame_resolver_demo.py
```
