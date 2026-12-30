# Knowledge Engine (框架语义自演化知识底座)

`knowledge_engine` 是一个基于 **框架语义学（Frame Semantics / FrameNet）** 的双引擎自演化知识底座组件。它将非结构化业务语料转化为**高密度、消解指代歧义的结构化事件实例**与**持续演进的概念语义帧本体**，为上层意图识别、任务规划与场景代理提供低上下文消耗（Context-Efficient）、越用越聪明的领域记忆支撑。


**场景定位**
> 精力只需要 100% 聚焦在打磨结构化事件（instances）和因果规律（frames）的纯度上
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
python .\scripts\seed_framenet.py -w "D:\(\path\to\your_workspace\)" -s "D:\datasets\framenet_v17" --frames Creating Causation Deciding Finding_out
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

## 五、 宿主系统集成规范（双模式接入）

本引擎支持以下两种零侵入集成模式，满足从“个人/团队 Agent 外挂外脑”到“后台高并发批处理流水线”的全场景需求：

### 模式 A：MCP Server 挂载主流 Agent（零额外 API 成本，推荐）

通过 `mcp_server.py` 将知识底座封装为标准 **Model Context Protocol (MCP)** 服务，直接挂载至 **OpenCode、Claude Code、Codex** 等具备强推理能力的宿主 Agent：

* **本地零 Token 预处理**：`prepare_extraction_candidates` 仅在本地执行分词与词表路由（`ai_judge=None`），将消歧、裂变与槽位共指还原直接交由宿主 Agent 在单次思考中完成，再通过 `commit_structured_knowledge_batch` 原子落盘。
* **读写严格隔离**：读侧提供 `search_instances_by_entity`（排障反查入口）、`list_available_frames`、`explore_frame_context` 与 `query_event_instances`；写侧配套 `link_frame_relations` 图谱治理工具消除孤岛。

**MCP 挂载配置示例（OpenCode / Claude Desktop）**：

```json
  "mcp": {
    "servers": {
      "knowledge-engine": {
        "type": "local",
        "command": [
          "D:\\code-repo\\Knowledge-Integration\\langgraph\\.venv\\Scripts\\python.exe",
          "D:\\code-repo\\Knowledge-Integration\\langgraph\\components\\knowledge_engine\\mcp_server.py"
        ],
        "cwd": "D:\\code-repo\\Knowledge-Integration\\langgraph\\components\\knowledge_engine",
        "enabled": true,
        "timeout": 30000
      }
    }
  }
```

*(注：建议同步将配套的 `AGENTS.md` 操作协议放入工作空间根目录，以约束宿主 Agent 严格遵守读写分离与正则命名铁律。)*

### 模式 B：Python SDK 独立工作流编排（依赖倒置注入）

若需在后台异步批处理或自定义 LangGraph 状态机中独立运行：

1. **LLM 依赖注入**：宿主侧通过构造函数属性注入实现了 `MWEJudge`、`LUJudge`、`FrameMatchJudge`、`FrameCreator` 与 `RoleExtractor` 协议的适配器，使知识底座自动享受结构化 JSON 自愈、模型降级容灾与 Token 成本追踪。
2. **禁止直接操作数据目录**：上层业务 Agent 读写知识库必须通过 `FrameRepositoryAdapter` / `InstanceRepositoryAdapter` 或 MCP 工具接口，严禁绕过接口直接修改 `frames/*.json` 或 `instances/*.jsonl`。

---

## 六、 运行端到端验证示例

```powershell
# 1. 运行 SDK 独立流水线异步验证示例
python .\examples\run_frame_resolver_demo.py

# 2. 启动 MCP 服务端（供宿主 Agent 通过 stdio 连接）
python .\mcp_server.py
```

## 七、 实战测试
> 以按“初始化对齐 -> 写侧知识沉淀 -> 读侧因果推理”的闭环顺序进行端到端测试，验证底座的演进与推理能力

### 测试指令 1 种子检索（验证读侧连通性）：
> 重启后，在 OpenCode 中发送以下测试指令，验证内存三索引是否生效

“查看当前知识库中已有哪些可用框架，并展开 Building 和 Placing 的前缀约束与核心槽位定义。”
* **预期结果**：OpenCode 调用 list_available_frames 返回你刚导入的 8 个框架，并调用 explore_frame_context 输出清晰的核心槽位（Core FEs）与继承关系
* **实际输出(耗时18.1s)**：
```
当前知识库共 8 个框架：Building、Cause_change、Emptying、Filling、Getting、Installing、Placing、Removing。
Building（建造/组装）
- 定义：Agent 把 Components 拼装/构建成 Created_entity。
- 核心槽位：Agent、Components、Created_entity
- 外围槽位：Instrument、Place、Purpose、Time、Means、Manner
- 前后置约束：无
Placing（放置）
- 定义：Agent 将 Theme 放到目标位置 Goal（强调 Theme 而非 Goal 效果，区别于 Filling/Removing）。
- 核心槽位：Agent、Theme、Goal、Cause
- 外围槽位：Source、Path、Manner、Means、Place、Time、Area、Distance、Speed
- 前后置约束：前置依赖步骤 → Removing（放置前需先移除/腾出）
```

* **知识底座调用链** : 
1. knowledge-engine_list_available_frames  
2. knowledge-engine_explore_frame_context [frame_name=Building] knowledge-engine_explore_frame_context [frame_name=Placing]
---

### 测试指令 2 写入私有因果链（验证冲突裂变与状态机挂载）：
> 真实复杂排障案例进行灌入测试，验证底座能否将长篇人工经验拆解为条件触发 + 多阶段因果状态机并挂载到现有种子上

“请将以下真实 CI/CD 排障复盘按因果状态机沉淀到知识库（保留脚本锚点与具体文件名作为标准实体参数）：
kms_package 打包任务执行 build_image_tar.py 的 build_gv_task（第551行报 mv /usr1/build/output/kms_gv_runner.tar 失败，cannot stat: No such file or directory），该 tar 由上游 gv 任务产出（sdk_build.sh IMG_NAME=gv -> kms_gv_build.sh -> src/kms_gv/makefile.d -> build_docker_gv.py docker save 并 mv 到共享卷）。根因是产物链路存在两类缺陷：一是静默成功陷阱——build_docker_gv.py 参数不足时 return 0、kms_gv_build.sh 不校验产物，使上游任务可能成功退出但未产出 tar；二是下游 build_gv_task 对共享卷（NFS/EFS 属性缓存）的秒级可见性延迟零容忍，依赖任务刚结束即 mv 会因产物暂不可见而报错”
* **预期结果**：
	1. OpenCode 走 prepare → commit_structured_knowledge_batch 两步闭环；
	2. 新生成的领域子帧通过 Inherits from 挂载到 Placing / Building 等种子上，并通过 Precedes / Is Causative of 建立上游生产与下游移动失败的因果边；
	3. 检查 build_erros_domain\instances\ 下是否生成了对应的 .jsonl 文件，且槽位中准确填入了 kms_gv_runner.tar、build_image_tar.py:551 等实体。

* **实际输出(2m 16s)**:
```
已沉淀 4 个新语义帧，构建出如下因果状态机：
Artifact_production ──Precedes──▶ Downstream_artifact_missing_failure ◀──Is Causative of── Silent_success_trap
                                                                       ◀──Is Causative of── Shared_volume_visibility_delay
帧名	激活词元	核心槽位（标准实体锚点）
Artifact_production	产出.v	Producer=gv任务(sdk_build.sh IMG_NAME=gv) · Script_chain=sdk_build.sh→kms_gv_build.sh→src/kms_gv/makefile.d→build_docker_gv.py · Artifact=kms_gv_runner.tar · Shared_volume=共享卷
Downstream_artifact_missing_failure	失败.v	Task=build_image_tar.py:551 build_gv_task · Artifact=/usr1/build/output/kms_gv_runner.tar · Error=cannot stat: No such file or directory · Producing=上游gv任务
Silent_success_trap	静默成功.n	Tool=build_docker_gv.py(return 0) · Calling_script=kms_gv_build.sh(不校验产物) · Missing_output=kms_gv_runner.tar · Exit_status=return 0
Shared_volume_visibility_delay	可见性延迟.n	Producer=上游gv任务 · Consumer=build_gv_task · Artifact=kms_gv_runner.tar · Shared_volume=NFS/EFS · Delay=秒级属性缓存延迟
两条根因分支（静默成功 / 共享卷可见性延迟）均以 Is Causative of 汇入下游 mv 失败，上游产物链以 Precedes 指向该失败节点——完整复现了“产物产出→依赖消费”的失效时序。
```
* **框架关系抽样**：
   * **Artifact_production**:   "relations": [{"relation_type": "Precedes","target_frame": "Downstream_artifact_missing_failure"}]
   * **Downstream_artifact_missing_failure**: "relations": []
   * **Shared_volume_visibility_delay**:   "relations": [{"relation_type": "Is Causative of","target_frame": "Downstream_artifact_missing_failure"}]
   * **Silent_success_trap**:   "relations": [{"relation_type": "Is Causative of","target_frame": "Downstream_artifact_missing_failure"}]

* **实例层抽样**：
   * **Artifact_production**:   {"anno_id": "anno_2245bfc3e0bd", "frame_name": "Artifact_production", "lu": "产出.v", "text_raw": "该 tar 由上游 gv 任务产出（sdk_build.sh IMG_NAME=gv -> kms_gv_build.sh -> src/kms_gv/makefile.d -> build_docker_gv.py docker save 并 mv 到共享卷）", "target_spans": [{"span_text": "产出", "start": 15, "end": 17}], "roles": {"Producer_task": {"text": "上游 gv 任务", "resolved_entity": "gv 任务 (sdk_build.sh IMG_NAME=gv)"}, "Script_chain": {"text": "sdk_build.sh IMG_NAME=gv -> kms_gv_build.sh -> src/kms_gv/makefile.d -> build_docker_gv.py docker save 并 mv 到共享卷", "resolved_entity": "sdk_build.sh(IMG_NAME=gv)→kms_gv_build.sh→src/kms_gv/makefile.d→build_docker_gv.py"}, "Artifact": {"text": "该 tar", "resolved_entity": "kms_gv_runner.tar"}, "Shared_volume": {"text": "共享卷", "resolved_entity": "共享卷(NFS/EFS)"}}, "created_at": 1798619661.7267563}

   * **Downstream_artifact_missing_failure**: {"anno_id": "anno_1202eb41ed08", "frame_name": "Downstream_artifact_missing_failure", "lu": "失败.v", "text_raw": "kms_package 打包任务执行 build_image_tar.py 的 build_gv_task（第551行报 mv /usr1/build/output/kms_gv_runner.tar 失败，cannot stat: No such file or directory）", "target_spans": [{"span_text": "失败", "start": 101, "end": 103}], "roles": {"Task": {"text": "build_image_tar.py 的 build_gv_task", "resolved_entity": "build_image_tar.py:551 build_gv_task"}, "Artifact": {"text": "/usr1/build/output/kms_gv_runner.tar", "resolved_entity": "kms_gv_runner.tar"}, "Error": {"text": "cannot stat: No such file or directory", "resolved_entity": "mv 报错 cannot stat: No such file or directory"}, "Producing_task": {"text": null, "resolved_entity": "上游 gv 任务"}}, "created_at": 1798619661.7302814}

   * **Shared_volume_visibility_delay**:   {"anno_id": "anno_45c531ed33e2", "frame_name": "Shared_volume_visibility_delay", "lu": "可见性延迟.n", "text_raw": "二是下游 build_gv_task 对共享卷（NFS/EFS 属性缓存）的秒级可见性延迟零容忍，依赖任务刚结束即 mv 会因产物暂不可见而报错", "target_spans": [{"span_text": "可见性延迟", "start": 40, "end": 45}], "roles": {"Producer_task": {"text": "依赖任务", "resolved_entity": "上游 gv 任务"}, "Consumer_task": {"text": "build_gv_task", "resolved_entity": "build_image_tar.py build_gv_task"}, "Artifact": {"text": "产物", "resolved_entity": "kms_gv_runner.tar"}, "Shared_volume": {"text": "共享卷（NFS/EFS 属性缓存）", "resolved_entity": "NFS/EFS 共享卷"}, "Delay": {"text": "秒级可见性延迟零容忍", "resolved_entity": "属性缓存导致的秒级可见性延迟"}}, "created_at": 1798619661.7853963}

   * **Silent_success_trap**:   {"anno_id": "anno_1ec35fd48bad", "frame_name": "Silent_success_trap", "lu": "静默成功.n", "text_raw": "根因是产物链路存在两类缺陷：一是静默成功陷阱——build_docker_gv.py 参数不足时 return 0、kms_gv_build.sh 不校验产物，使上游任务可能成功退出但未产出 tar", "target_spans": [{"span_text": "静默成功", "start": 16, "end": 20}], "roles": {"Tool": {"text": "build_docker_gv.py", "resolved_entity": "build_docker_gv.py"}, "Calling_script": {"text": "kms_gv_build.sh", "resolved_entity": "kms_gv_build.sh"}, "Missing_output": {"text": "未产出 tar", "resolved_entity": "kms_gv_runner.tar"}, "Exit_status": {"text": "参数不足时 return 0", "resolved_entity": "return 0 (成功退出)"}}, "created_at": 1798619661.7767684}

* **知识底座调用链** : 
1. knowledge-engine_prepare_extraction_candidates [raw_text=kms_package 打包任务执行 build_image_tar.py 的 build_gv_task（第551行报 mv /usr1/build/output/kms_gv_runner.tar 失败，cannot stat: No such file or directory），该 tar 由上游 gv 任务产出（sdk_build.sh IMG_NAME=gv -> kms_gv_build.sh -> src/kms_gv/makefile.d -> build_docker_gv.py docker save 并 mv 到共享卷）。根因是产物链路存在两类缺陷：一是静默成功陷阱——build_docker_gv.py 参数不足时 return 0、kms_gv_build.sh 不校验产物，使上游任务可能成功退出但未产出 tar；二是下游 build_gv_task 对共享卷（NFS/EFS 属性缓存）的秒级可见性延迟零容忍，依赖任务刚结束即 mv 会因产物暂不可见而报错。]
MCP error -32001: Request timed out 

2. knowledge-engine_prepare_extraction_candidates [raw_text=kms_package 打包任务执行 build_image_tar.py 的 build_gv_task 报 mv kms_gv_runner.tar 失败 cannot stat No such file or directory。该 tar 由上游 gv 任务产出。根因一是静默成功陷阱，build_docker_gv.py 参数不足时 return 0，kms_gv_build.sh 不校验产物。根因二是下游 build_gv_task 对共享卷 NFS/EFS 属性缓存秒级可见性延迟零容忍。]

3. knowledge-engine_commit_structured_knowledge_batch

### 测试指令 3 模拟线上报错定位（验证推理赋能）：
> 开启一个全新的 OpenCode 对话窗口，模拟线上遭遇同类报错，测试代理能否借助知识底座输出专家级根因

“线上构建流水线报错：mv: cannot stat '/output/kms_gv_runner.tar': No such file or directory，请先检索知识底座中的相关排障规则与历史案例，再给出根因排查方案。”

* **预期结果**：
   代理不再停留在“检查文件路径是否存在”的通用废话，而是顺着知识底座的 Is Preceded by 与因果边，直接定位出上游 sdk_build.sh 链路，并精准指出需排查脚本静默 return 0 陷阱与 NFS 共享卷秒级可见性延迟

* **实际输出(2m 16s)**:
   ```
   知识底座中已命中完整的因果链，与本次报错高度吻合（同一产物 kms_gv_runner.tar，仅路径前缀不同）。
   知识底座召回结论
   故障语义帧：Downstream_artifact_missing_failure（下游任务消费共享卷产物时产物缺失，cannot stat 失败的因果汇聚点）
   三个根因帧（均指向上述故障）：
   根因帧	机制	关系
   Silent_success_trap	build_docker_gv.py 参数不足时 return 0，kms_gv_build.sh 不校验产物 → 上游"成功"退出但没产出 tar	Is Causative of
   Shared_volume_visibility_delay	下游 build_gv_task 对 NFS/EFS 属性缓存秒级延迟零容忍，依赖任务刚结束即 mv 会暂不可见	Is Causative of
   Artifact_production	上游 gv 任务脚本链：sdk_build.sh(IMG_NAME=gv)→kms_gv_build.sh→src/kms_gv/makefile.d→build_docker_gv.py docker save 并 mv	Precedes
   根因排查方案（按因果链顺序）
   第 1 步 · 确认上游是否真产出（排除静默成功陷阱）
   - 查上游 gv 任务的日志：build_docker_gv.py 是否报参数不足却 return 0。
   - 检查 kms_gv_build.sh 是否有"产物存在性校验"（test -f .../kms_gv_runner.tar || exit 1）；若无即是静默成功，需补校验。
   第 2 步 · 确认产物落盘位置与可见性
   - 在上游任务结束后，直接 ls -l /output/kms_gv_runner.tar（及历史路径 /usr1/build/output/）确认文件是否存在。
   - 若文件存在但下游 mv 瞬间报缺失 → 判定为 Shared_volume_visibility_delay：属 NFS/EFS 属性缓存延迟。
   第 3 步 · 分流修复
   - 若为静默成功：build_docker_gv.py 参数/命令错误时返回非 0，调用脚本加产物校验断言。
   - 若为可见性延迟：下游 mv 前加 sync / 重试等待（until [ -f ... ]; do sleep 1; done），或下游改为校验后重试而非立即 mv。
   第 4 步 · 验证闭环
   - 修正后重跑，日志中应确认脚本链全绿且 kms_gv_runner.tar 稳定可被下游 stat 到。
   建议：优先核对 build_image_tar.py 的 build_gv_task 是否在依赖任务结束后立即 mv（无等待），这是本类报错最常见的触发形态。
   ```

* **知识底座调用链** :
1. knowledge-engine_list_available_frames

2. [
⚙knowledge-engine_explore_frame_context [frame_name=Downstream_artifact_missing_failure]
⚙knowledge-engine_explore_frame_context [frame_name=Artifact_production]
⚙knowledge-engine_explore_frame_context [frame_name=Shared_volume_visibility_delay]
⚙knowledge-engine_explore_frame_context [frame_name=Silent_success_trap]
]

3. [
⚙knowledge-engine_query_event_instances [frame_name=Downstream_artifact_missing_failure, limit=10]
⚙knowledge-engine_query_event_instances [frame_name=Artifact_production, limit=10]
⚙knowledge-engine_query_event_instances [frame_name=Shared_volume_visibility_delay, limit=10]
⚙knowledge-engine_query_event_instances [frame_name=Silent_success_trap, limit=10]   
]

4. [
⚙knowledge-engine_explore_frame_context [frame_name=Cause_change]
⚙knowledge-engine_explore_frame_context [frame_name=Building]   
]

### 测试指令 4 模拟线上报错多日志片段定位（验证噪声环境下推理赋能）：
> 测试上游输入大量日志切片的场景，测试代理能否借助知识底座输出的质量退化情况

"“【关键报错片段】：[2026/12/23 10:52:51.266 GMT+08:00] [INFO] [BUILD:build_execute] : launched task
[2026/12/23 10:52:51.274 GMT+08:00] [INFO] [BUILD:build_execute] : start to get result.
[2026/12/23 10:52:51.816 GMT+08:00] + /bin/bash Kms/CI/build/script/tar_build.sh
[2026/12/23 10:52:51.816 GMT+08:00]
[2026/12/23 10:52:51.816 GMT+08:00] [2026-12-23 10:52:51][INFO][gzip cli for tar package(pigz)][build_image_tar.py, 88]
[2026/12/23 10:52:51.816 GMT+08:00] mv: cannot stat '/output/kms_gv_runner.tar': No such file or directory
[2026/12/23 10:52:51.816 GMT+08:00] [2026-12-23 10:52:51][ERROR][fail to build docker, cmd(mv /output/kms_gv_runner.tar /gv_image/)][build_image_tar.py, 551]
[2026/12/23 10:52:51.951 GMT+08:00] [ERROR] [BUILD:build_execute] : script returned exit code 255, exitMessage: command run failed
[2026/12/23 10:52:52.627 GMT+08:00] [ERROR] [BUILD:build_execute] : Error message is empty
[2026/12/23 10:52:52.628 GMT+08:00] [ERROR] [BUILD:build_execute] : Failed to complete this step
[2026/12/23 10:52:52.630 GMT+08:00] [ERROR]  : Failed to complete this step. Error message: null，请先检索知识底座中的相关排障规则与历史案例，再给出根因排查方案。”"

* **预期结果**：该切片集合包含`kms_gv_runner.tar`, 如果分词阶段正确，理论上可以找到根因

* **实际输出(54.6)**:
```
知识底座命中完整因果链（Artifact_production → Downstream_artifact_missing_failure ← 由 Silent_success_trap / Shared_volume_visibility_delay 引发），且有同一 kms_gv_runner.tar 报错的完整历史案例。据此给出根因排查方案。
报错定位
build_image_tar.py:551 的 build_gv_task 执行 mv /output/kms_gv_runner.tar → cannot stat: No such file or directory。属下游产物缺失失败（Downstream_artifact_missing_failure），本质是上游 gv 任务未在共享卷上产出该 tar，或产出了但下游看不到。
根因候选（按因果链，必须先查上游产物 = prev_step: Artifact_production）
① 静默成功陷阱（Silent_success_trap）— 概率最高
- 上游链路：sdk_build.sh(IMG_NAME=gv) → kms_gv_build.sh → src/kms_gv/makefile.d → build_docker_gv.py（docker save + mv 到共享卷）
- 缺陷：build_docker_gv.py 参数不足时 return 0，而 kms_gv_build.sh 不校验产物是否生成，导致上游任务“成功退出”但 tar 根本没产出。
② 共享卷可见性延迟（Shared_volume_visibility_delay）
- 下游依赖任务结束即 mv，对 NFS/EFS 属性缓存导致的秒级可见性延迟零容忍，产物“合法存在”但瞬时不可见 → 误报 not found。
排查步骤
1. 先定位上游 gv 任务日志：确认其是否真正 docker save 出 kms_gv_runner.tar 并 mv 成功——这是判断 ①/② 的分水岭。
2. 查路径一致性：本次报错路径是 /output/kms_gv_runner.tar，历史案例为 /usr1/build/output/...，确认本次 IMG_NAME/输出目录参数是否正确传入（参数缺失正会触发 ①的 return 0）。
3. 验证产物实存：在共享卷上 ls -l /output/kms_gv_runner.tar，若等待数秒后出现 → 命中 ②；始终不存在 → 命中 ①。
修复建议
- 治本①：在 build_docker_gv.py 关键分支（参数校验失败处）改为非 0 退出；kms_gv_build.sh 增加 test -f 产物存在性校验，缺失即 fail-fast。
- 治本②：下游 mv 前增加重试/轮询（或 sync + 短延后），消除对共享卷即时可见性的零容忍假设。
- 临时规避：确认无并发抢占同名 tar 后，重跑上游 gv 任务再重试打包任务。
需要我进一步拉取上游 gv 任务日志或核对本次 tar_build.sh 的参数传递吗？
```

* **知识底座调用链** :
1. [
⚙knowledge-engine_list_available_frames 
⚙knowledge-engine_prepare_extraction_candidates [raw_text=[INFO] [BUILD:build_execute] : launched task. start to get result. + /bin/bash Kms/CI/build/script/tar_build.sh. [INFO][gzip cli for tar package(pigz)][build_image_tar.py, 88]. mv: cannot stat '/output/kms_gv_runner.tar': No such file or directory. [ERROR][fail to build docker, cmd(mv /output/kms_gv_runner.tar /gv_image/)][build_image_tar.py, 551]. script returned exit code 255, exitMessage: command run failed.]
MCP error -32001: Request timed out
]

2. [
⚙knowledge-engine_explore_frame_context [frame_name=Downstream_artifact_missing_failure]
⚙knowledge-engine_explore_frame_context [frame_name=Artifact_production]
⚙knowledge-engine_explore_frame_context [frame_name=Shared_volume_visibility_delay]
⚙knowledge-engine_explore_frame_context [frame_name=Silent_success_trap]   
]

3. [
⚙knowledge-engine_query_event_instances [frame_name=Downstream_artifact_missing_failure, limit=10]
⚙knowledge-engine_query_event_instances [frame_name=Artifact_production, limit=10]
⚙knowledge-engine_query_event_instances [frame_name=Shared_volume_visibility_delay, limit=10]
⚙knowledge-engine_query_event_instances [frame_name=Silent_success_trap, limit=10]   
]
