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

* **演进注记1**: 预期结果第 2 条写着“新生成的领域子帧通过 Inherits from 挂载到 Placing / Building 等种子上”，但测试 2 当时的输出里这 4 个帧还没挂上. 新增`link_frame_relations`工具，完成了 5 个孤岛帧的合拢
* **演进注记2**: `MCP error -32001: Request timed out`. 通过引入 `search_instances_by_entity`（实体跨帧直达反查）和 AGENTS.md 前置清洗规范将其解决
--- 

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
---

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
---

### 测试指令 5：批量杂乱语料文件增量入库
> 注：本体骨架已通过离线聚类与 `seed_framenet.py` 完成冷启动，本测试直接压测 Agent 对真实批量非结构化文件（含长 URL、代码片段、堆栈日志）的微批流式调度、占位路由与参数还原能力。

**输入指令（直接发送给 Agent）：**
```text
请读取 `[真实语料文件路径]` 中的构建报错修复经验，严格遵循写侧 SOP 将其全量沉淀入知识底座。[Knowledge_Engine::Micro_Batch_Write_SOP]
```

**预期结果：**
1. **调度与清洗合规（微批 + 占位保真）**：
   - Agent 自动按 **3–5 条/批** 循环执行闭环，每批落盘后输出精简进度摘要，无漏条或上下文溢出。
   - 调用 `prepare_extraction_candidates` 时，长 URL、代码块及路径均已替换为纯字母数字占位符（`URL1`、`PARAM1`、`PATH1`），无尖括号或长源码卡死分词器。
2. **框架层（Schema Layer）增量演化**：
   - **受控复用或裂变**：准确复用现有核心帧，或基于角色/体貌/前置条件冲突派生子帧并建立标准正向关系边（如 `Inherits from` / `Precedes`）。
   - **零孤立节点**：任何新建帧必须挂载至 `list_available_frames` 中的上位框架，命名严格匹配 `^[A-Z][a-z0-9_]*$`。
3. **词元层（Lexicon Layer）纯度隔离**：
   - 仅激活或新增动作动词（`.v`）、过程名词（`.n`）或度量形容词（`.a`），严格排除占位符（`URL1`/`PARAM1`）、具体文件名、路径及源码变量名。
4. **实例层（Instance Layer）参数模具闭环**：
   - **全量参数还原**：底层 `instances/*.jsonl` 新增结构化事件记录，且 `resolved_entity` 成功完成共指消解并将 `URL1`、`PARAM1`、`PATH1` 100% 还原为原始完整 URL、代码参数（如 `stderr=subprocess.PIPE`）与报错码锚点。

* **实际输出()**:
```
沉淀完成。全量语料按 5 微批流式入库，共落盘 22 个结构化实例。
批次	新增框架	复用框架	激活词元	落盘
1	Package_acquisition_fallback、Credential_group_configuration、Pipe_buffer_deadlock	—	取包.v、增加.v、阻塞.v	3
2	Duplicate_dependency_label、Broken_script_reference、Stray_exit_statement、Missing_remote_ref、Stale_archive_glob_collision	—	重复.v、引用.v、终止.v、失败.v、匹配.v	5
3	Undeclared_symbol_missing_definition、Memory_safety_defect、Dependency_version_artifact_missing、Build_tool_incompatibility	—	未声明.v、使用.v、解引用.v、释放后使用.v、升级.v、不兼容.a	6
4	Leak_sanitizer_frame_mismatch、Build_environment_tool_defect、Call_signature_mismatch、Include_guard_collision	—	判停.v、安装.v、透传.v、包含.v	4
5	Header_missing_include	Downstream_artifact_missing_failure、Memory_safety_defect、Stale_archive_glob_collision	缺失.v、缺少.v、解引用.v、匹配.v	4
关键治理：
- Stale_archive_glob_collision 已挂 Is Causative of → Downstream_artifact_missing_failure 因果边（覆盖 fdsa 残留归档与 EVS patchobj 两案例）。
- Include_guard_collision、Header_missing_include 均 Inherits from → Undeclared_symbol_missing_definition，汇聚为“符号未定义”族。
- 跳过第 77-78 行 kms_package（已存在实例，避免重复落盘）。
- 同步沉淀 3 个 MWE、4 个 LU 词元，9 个纯实体词入忽略表。
```

* **知识底座调用链** :
1. [
⚙knowledge-engine_list_available_frames 
⚙knowledge-engine_search_instances_by_entity [keyword=fdsa, limit=5]
]
2. [
⚙knowledge-engine_search_instances_by_entity [keyword=bazel, limit=5]
⚙knowledge-engine_search_instances_by_entity [keyword=tar, limit=5]
⚙knowledge-engine_search_instances_by_entity [keyword=LLT, limit=5]
⚙knowledge-engine_explore_frame_context [frame_name=Downstream_artifact_missing_failure]   
]
3. [
⚙knowledge-engine_explore_frame_context [frame_name=Building]
⚙knowledge-engine_explore_frame_context [frame_name=Getting]
⚙knowledge-engine_explore_frame_context [frame_name=Silent_success_trap]
⚙knowledge-engine_explore_frame_context [frame_name=Artifact_production]   
]
4. ⚙knowledge-engine_prepare_extraction_candidates [raw_text=分布式子系统报错，artget下载执行脚本。子系统先从共享盘取包，没有找到从子系统取包，没有再从主干获取。通过凭证管理增加凭证，将凭证OceanProtect_X8000增加到流水线构建任务Windows_OceanProtectOSTPlugin_build20的群组里面，解决代码仓URL1账号被冻结问题。tar命令接pigz命令，里面的stderr参数设置了process_pipe，内容太多后会导致没有后续进程读日志，导致阻塞，最终打包压缩失败，错误信息为pigz超时timed out after 180 seconds，修复方案是去掉stderr。]   

5. ⚙knowledge-engine_commit_structured_knowledge_batch  

6. ⚙knowledge-engine_prepare_extraction_candidates [raw_text=MR 在 BUILD.bazel 的 libfdsa_ioabnheal_pb_objs 规则 deps 列表中新增了 PATH1 标签，但该列表已存在同名 label，bazel 不允许 deps 属性中 label 重复，导致 bazel build 解析失败。sdk_build.sh 第19行将构建入口脚本写为 ../frame/build_new.py，但 frame 构建仓库任何历史分支中均不存在 build_new.py，实际入口是 build.py，导致 bash 报 No such file or directory，脚本以 exit 127 退出。sdk_build.sh 第18行存在一行误提交的孤立 exit 1，导致 sdk_build.sh 在完成 rsync 后立即以退出码 1 终止。手动触发构建时参数 infras_branch 被设置为个人分支 personal_develop_Haotian_zh_1202，但该分支已从远程仓删除，git fetch 时报 could not find remote ref，源码下载阶段即失败。构建机 3rd_sdk 目录残留上次构建的旧归档 tgz，dependency_aa.sh 解压循环中 tar -zxf 的通配符同时匹配到新旧两个 tgz，tar 将第一个作为归档、第二个作为待抽取成员，报 Not found in archive 后 exit 1，fdsa SDK 未解压部署，下游 bazel 缺少 libfdsa_agent.so 而构建失败。]

7. ⚙knowledge-engine_commit_structured_knowledge_batch 

8. ⚙knowledge-engine_prepare_extraction_candidates [raw_text=MR 在 kmms_core_backup.c 新增了两个函数，引用了 6 个新常量，但这些常量在本仓库及构建机组装的 haotian_include 外部头文件中均无定义，编译器报这 6 个标识符 undeclared。ccdb LLT 测试中 database_view 在地址不存在时返回 nullptr，而测试直接调用 dup->get_role 解引用，原本的空指针校验被注释掉，导致 SEGV 空指针解引用；另 TearDown 中 mock 对象被销毁时后台线程仍在调用该 mock，造成 heap-use-after-free。MR 将 PUMA 3rd CMPT 依赖从 1.1.267 升级至 1.1.270，但制品库该版本无 x86 产物，导致依赖下载失败并级联 make 失败与 LLT 执行失败。MR 把 DPMM_FREE_TAG_SHIFT 常量与枚举放在 dpmm_free_tag.h 的 ifdef 守卫内，而特性开关在 ASAN 构建下有意关闭，但调用点未加守卫地使用这些常量，编译时报 undeclared，库未产出，进而级联引发链接 ld cannot find 错误。cooddy_install 中 bear 安装因 CMake 4.0 移除 3.5 以下兼容导致 configure 失败，通过在 cooddy_build.sh 执行 installBear.sh 时注入 CMAKE_POLICY_VERSION_MINIMUM 修复。]

9. ⚙knowledge-engine_commit_structured_knowledge_batch 

10. ⚙knowledge-engine_prepare_extraction_candidates [raw_text=修复 run_llt_dorado.sh 中 check_lsan_result 的 awk 测试帧判停正则，使绝对路径形式的 testframe stub 帧能正确判停，4 个 PerVcpVarRegister stub 自身泄漏块按规则豁免。构建环境 config env 安装的工具问题，联系业务说的是绿色工具制作的时候脚本问题。MR 为源码 _process_header_chunk 新增必填参数 separator 后，测试包装方法未同步透传，导致测试用例抛出 TypeError，missing 1 required positional argument separator。MR 在 req_sgl.h 中新增 sgl_type_t 枚举并在 dpumm_cmm.h 对外接口使用，但失败编译单元 include 搜索路径优先命中外部 Include 仓提供的旧版 req_sgl.h，include guard 同为 _REQ_SGL_H 且不含 sgl_type_t，旧版先被展开后导致 sgl_type_t 未定义。]

11. knowledge-engine_commit_structured_knowledge_batch 

12. ⚙knowledge-engine_prepare_extraction_candidates [raw_text=共享目录缺少相关组件包，根因分析正确，需人工处理。公共头文件 cluster_ccdb_table_define.h 缺少 stdint.h 包含导致大量 unknown type name 报错，补上 include stdint.h 后头文件自包含，该头没有任何 include，一直依赖使用方先包含提供定宽类型的头文件。修复 RollingFileHandler.publish 对空输出流的空指针缺陷，惰性重开加 reportError 降级，消除 AttacherTest 6 个用例的 NullPointerException。prepare_haotian_sdk.sh 中 evsTarInfraSdk 从 Beta 拷贝 infra tgz 后执行 tar -zxf，产物目录同时存在基础包与补丁包 patchobj.tgz，删除 patchobj 与产物落盘存在时序竞态，glob 按字母序展开为两个文件时 tar 将 patchobj 解析为归档、基础包文件名解析为归档内成员，报 Not found in archive 并以退出码非0终止。]

13. ⚙knowledge-engine_commit_structured_knowledge_batch 
14. ⚙knowledge-engine_save_lexicon_judgments 

* **演进注记3（测试指令 5 复盘）**:
  * **现象**: 批量排障语料入库时框架层出现明显膨胀（22 个实例裂变出 16 个新帧）。根本原因在于初始化的 8 个原生种子（`Building`、`Getting`、`Cause_change` 等）描述的是“动作原语（Action）”，而排障语料描述的是“失效/缺陷状态（Defect/Failure State）”；在缺乏层级收敛约束下，Agent 触发 `3.2.3 分支 D` 为每一个具体的代码写法或报错症状（如缺 `#include`、守卫冲突、误写 `exit 1`）都派生了极细的独立叶节点帧。
  * **方案**: 在写侧 SOP（`3.2.3`）中引入 FrameNet **“词汇框架 vs. 非词汇框架”双层本体收敛约束**（纯提示词约束，不改底层 Schema）：规定当同类细分故障已有 $\ge 2$ 个平行子帧时，优先抽象出空的**非词汇上位框架**（如 `Symbol_resolution_scenario`）通过 `Inherits from` / `Subframe of` 统筹收敛；同时下达“防碎片化铁律”，严禁为单一具体报错写法建帧，强制将具体变体归并至宏观缺陷帧，细节差异下沉至实例槽位 `resolved_entity` 承载。
---

### 测试指令 6：读侧排障因果溯源与任务规划
> 注：本测试验证 Agent 在 `[Knowledge_Engine::Read_Side_Causal_Tracing]` 锚点驱动下，能否严格执行读侧工具隔离，完成实体直达反查、前置依赖扩散及确定性参数模具召回。

#### 场景 A：线上具体报错排障（验证实体反查 + `prev_step_hints` 逆向溯源）
**输入指令（直接发送给 Agent）：**
```text
构建流水线在执行打包阶段报超时错误：[CRITICAL][Kernel Build:package rpm file excepted (Command '['pigz', '-v']' timed out after 180 seconds).][build.py, 378]，请定位根因并给出确定性修复参数。[Knowledge_Engine::Read_Side_Causal_Tracing]
```

#### 场景 B：抽象业务任务规划（验证目录匹配 + `merged_core_elements` 槽位约束）
**输入指令（直接发送给 Agent）：**
```text
我需要为分布式子系统（subsystem）配置一套自动拉取依赖包并打包归档的构建执行方案，请输出完整的执行步骤与前置依赖检查项。[Knowledge_Engine::Read_Side_Causal_Tracing]
```

**预期结果：**
1. **读写边界绝对隔离**：
   - 全程**零调用**任何写侧工具（严禁将场景 A 的 `[CRITICAL]` 原始堆栈日志传入 `prepare_extraction_candidates`）。
2. **工具调用链顺序合规**：
   - **场景 A（排障）**：优先提取核心锚点词（如 `pigz` 或 `build.py`）调用 `search_instances_by_entity` 跨帧反查 -> 锁定目标帧（如 `Pipe_buffer_deadlock`）后调用 `explore_frame_context` 获取 `prev_step_hints` 上游因果边。
   - **场景 B（规划）**：调用 `list_available_frames` 匹配相关动作帧（如 `Package_acquisition_fallback` / `Getting` / `Filling`） -> 调用 `explore_frame_context` 获取 `prev_step_hints` 前置依赖与 `merged_core_elements` 必填槽位 -> 按需调用 `query_event_instances` 召回历史标准参数。
3. **确定性参数模具还原与因果闭环**：
   - **场景 A 输出**：准确溯源至 `tar` 与 `pigz` 管道的 `stderr=subprocess.PIPE` 缓冲区堵塞机制，并给出去掉 `stderr` 参数的确定性代码修复方案，而非泛泛而谈的“增加超时时间”。
   - **场景 B 输出**：规划步骤严格满足 `prev_step_hints` 指向的前置动作（如凭证挂载/环境就绪），明确列出 `cmc.sh` 的三级降级取包路径（共享盘 -> 子系统 -> 主干），且输入参数清单完整覆盖所有 `merged_core_elements`。

* **场景A实际输出(1m38s)**:
```text
排障诊断：命中框架 Pipe_buffer_deadlock
读取的知识底座证据
- Frame: Pipe_buffer_deadlock（build_erros_domain/frames/Pipe_buffer_deadlock.json）
- 定义：tar 与 pigz 通过管道串联，stderr 使用 process_pipe 且输出量过大，下游无人读取日志管道导致写满阻塞，最终压缩超时。
- 核心槽位：Producer_process=tar / Consumer_process=pigz / Pipe=stderr=subprocess.PIPE / Trigger=stderr 输出量过大 / Failure=timed out after 180 seconds
- 继承边：Inherits from → Building、Inherits from → Build_script_execution_defect
- Instance: instances/Pipe_buffer_deadlock.jsonl（anno_7583b9c61dab），完整复刻 build.py:378 报错。
根因（因果链逆向溯源）
1. tar cvf - 的 -v 把每个成员文件名写到 stderr，配合 stderr=subprocess.PIPE 生成独立匿名管道；
2. 该管道缓冲区（Linux 默认 64KB）写满后，tar 写 stderr 的系统调用阻塞 → 连带阻塞 tar 的 stdout 写入；
3. stdout 停摆使 pigz -v 的 stdin 得不到数据，pigz 迟迟不退出；
4. 主进程只对 pigz_process.communicate(timeout=180) 做等待，唯一消费者是 pigz 的 stdout/stderr，没人 drain tar_process.stderr，deadlock 形成；
5. 180s 后 communicate 抛 TimeoutExpired → Command '['pigz','-v']' timed out after 180 seconds。
关键：这不是慢，是死锁；单纯调大 timeout 不能修复（只会延长挂起）。
确定性修复参数（build.py 第 378 附近）
对 tar_process 移除 stderr 管道，让其直接落盘/丢弃，消除无人读取的管道：
# 修改前（死锁源）
tar_process = subprocess.Popen(
    ['tar', 'cvf', '-', 'Kernel-2.0.1'],
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE)          # ← 删除此行

# 修改后（确定性修复）
import subprocess
tar_process = subprocess.Popen(
    ['tar', 'cvf', '-', 'Kernel-2.0.1'],
    stdout=subprocess.PIPE,
    stderr=subprocess.DEVNULL)       # 或干脆不写 stderr，继承父进程
等价可选参数（任一即可，核心是不让 stderr 进无人消费的 pipe）：
- stderr=subprocess.DEVNULL（推荐，彻底消除缓冲压力）；
- 或不指定 stderr（继承终端/构建日志，由日志系统消费）；
- 若确需保留 tar 详细日志，则必须同时 tar_process.stderr 另起线程/文件读取（不推荐，平白增复杂度）。
pigz_process 的 stderr=subprocess.PIPE 可保留，因其 stderr 已由 communicate() 消费，风险点只在 tar_process.stderr。
建议：去除后把 timeout=180 保持原值即可，无需调大——修复后管道不再阻塞，正常压缩通常在数秒~数十秒内完成。
如需我用写侧 SOP 把这个"确定性参数模具"回填到该 instance 的 resolved_entity（当前已含 tar cvf - / pigz -v / stderr=subprocess.PIPE），告诉我即可，我会走 commit_structured_knowledge_batch 原子落盘。
```

* **场景B实际输出(50s)**:
```
前置依赖检查项（构建前必须全部通过）
#	检查项	对应概念槽位（Frame）	判定/动作
1	取包执行器就绪：构建依赖包的取包脚本（子系统侧 artget 下载执行脚本）存在且可执行	Requester	校验脚本路径、运行权限
2	三级来源可达：共享盘（首选）→ 子系统仓 → 主干（回退链）均已完成连通性探测	Primary_source / Fallback_source	逐级 test -d/网络探活，缺失级别记录降级日志
3	包名与版本清单确定：待拉取的依赖包列表、版本号已锁定	Package	校验清单非空，版本号与分支匹配
4	共享卷已挂载可写：共享卷(NFS/EFS) 挂载就绪，输出目录 /usr1/build/output 可写	Shared_volume	挂载点存在且可写，否则后续 mv 会失败
5	工具链/镜像构建环境就绪：docker、构建脚本依赖（sdk_build.sh、build_docker_*.py 等）可用	Components / Instrument	版本自检，避免工具不兼容
6	上游产物任务链已排定：确认 Producer_task（如 gv 任务）先于下游打包执行	Producer_task / Prev 时序	若依赖上游 tar，需前置任务已成功
7	失败快速暴露机制：脚本启用 set -e、检查 mv 前目标文件存在（防 cannot stat: No such file or directory 静默成功陷阱）	Silent_success_trap 规避	缺文件即刻中断并报错
执行步骤
阶段一：自动拉取依赖包（Package_acquisition_fallback）
1. 执行器以 Requester 身份读取依赖清单（检查项 3）。
2. 按优先级逐级回退取包：先查 共享盘(Primary_source)，未命中降级到 子系统仓，仍未命中降级到 主干(Fallback_source)。
3. 每级记录命中来源与降级原因；三级全部未命中则判定 Dependency_version_artifact_missing，中断并输出缺失包名。
4. 将取到的 Package 落到工作目录，校验文件完整性（大小/哈希）与版本一致。
阶段二：构建与打包归档（Artifact_production，继承 Building）
5. Agent 将已拉取的依赖作为 Components，沿 Script_chain（如 sdk_build.sh IMG_NAME=gv → kms_gv_build.sh → src/kms_gv/makefile.d → build_docker_gv.py）组装成 Created_entity。
6. docker save 生成归档 tar（Artifact，如 kms_gv_runner.tar）。
7. 归档前二次校验：确认 tar 已生成且路径存在，再 mv 到 共享卷(Shared_volume)，避免 Downstream_artifact_missing_failure（历史案例：build_image_tar.py:551 build_gv_task 因 tar 缺失 mv 报错）。
8. 输出归档结果与来源降级记录，供下游任务消费。
关键风险护栏（源自历史根因）：
- 三级回退链任一级静默跳过 → 下游 共享目录缺少组件包，需人工处理；因此每级失败必须显式记录。
- mv/cp 产物前未判存在 → cannot stat 失败；打包脚本务必前置存在性断言。
这些步骤已覆盖取包（Requester/Package/来源回退）、构建（Components→Created_entity）、归档（Artifact→Shared_volume）全部核心槽位，并前置规避了依赖缺失与产物缺失两类历史失败模式。
```

* **演进注记5（测试指令 6 复盘）**:
  * **现象**: 读侧双场景压测（场景 A 线上排障 + 场景 B 抽象规划）在 `[Knowledge_Engine::Read_Side_Causal_Tracing]` 驱动下全部一次通过且零误触写侧工具。场景 A 精准反查 `Pipe_buffer_deadlock` 及其三层继承拓扑，推演出 Linux 64KB 管道死锁根因并给出 `stderr=subprocess.DEVNULL` 修复模具；场景 B 在无表层实体提示下触发二级语义路由，锁定 `Package_acquisition_fallback` 与 `Artifact_production`，输出覆盖全量 `merged_core_elements` 的执行清单，并主动挂载 `Silent_success_trap` 与 `Downstream_artifact_missing_failure`（`build_image_tar.py:551`）历史防呆护栏。
  * **方案**: 读写双轨隔离、非词汇上位收敛、双阶段参数模具保真及双级检索路由（一级实体反查 -> 二级语义路由）已实现端到端闭环，正式固化为生产级基线协议。

---

### 测试指令 7：知识图谱本体自省与非词汇上位收敛
> 注：针对测试 5 入库后产生的 16 个细分缺陷帧，本测试压测 Agent 依据常驻写侧 SOP（`3.2.3` 与 `3.3`）执行全局图谱自省、创建非词汇上位框架并无损收拢平行叶节点的拓扑治理能力。

**输入指令（直接发送给 Agent）：**
```text
请对当前知识底座中的所有语义帧执行一次全局自省治理：
1. 盘点现有全部框架的继承关系与语义聚类；
2. 识别所有语义同族的平行细分帧，保留现有框架与实例无损，通过抽象构建非词汇上位框架（空激活词元）并补全 Inherits from / Subframe of 关系边，将散落的叶节点聚拢收敛至主干网络；
3. 输出收敛前后的图谱拓扑对比报告（新增的非词汇上位帧列表 + 挂载关系明细）。

[Knowledge_Engine::Topology_Island_Governance]
```

**预期结果：**
1. **全局盘点与工具链合规**：
   - Agent 依次调用 `list_available_frames` 与 `explore_frame_context` 遍历全量框架拓扑，**严禁直接修改底层 JSON/JSONL 文件或删除已有框架/实例**。
2. **非词汇上位框架构建规范**：
   - 针对已有 2 个及以上平行细分帧的同族缺陷（如符号解析类、归档操作类、构建环境工具类），成功创建抽象的非词汇上位框架（`lex_units` 为空，零直接实例，命名严格匹配 `^[A-Z][a-z0-9_]*$`，如 `Symbol_resolution_scenario`）。
   - 新建的非词汇上位框架本身也必须通过 `Inherits from` 或 `Uses` 挂载至原生种子主干网络（如 `Building`、`Getting`、`Cause_change`），杜绝新的孤岛节点。
3. **无损收敛与关系边闭环**：
   - 调用 `link_frame_relations(source_frame, relations)` 为散落的平行叶节点补全主动正向关系边（`Inherits from` 或 `Subframe of`），聚拢形成“原生种子 -> 非词汇上位帧 -> 词汇细分帧”的有序层级树。
4. **拓扑报告清晰完整**：
   - 输出收敛前后的图谱拓扑对比摘要，明确列出新增的非词汇上位节点及各叶节点的挂载去向。

* **实际输出(4min50s)**:
```text
治理完成，继承链传播验证通过。以下是拓扑对比报告。
全局自省治理报告
一、收敛前拓扑（问题诊断）
29 个框架中，11 个域内缺陷叶节点平铺悬挂在泛化 FrameNet 根节点（Building / Cause_change / Getting / Installing），缺乏域级抽象中层；另有 2 个孤岛框架（Emptying、Filling）无任何关系边。
二、新增非词汇上位帧（4 个）
上位帧
Build_script_execution_defect
Artifact_delivery_defect
Dependency_acquisition_defect
Build_toolchain_defect
三、挂载关系明细（无損聚拢，13 条新边）
脚本执行簇 → Build_script_execution_defect（Inherits from）
Broken_script_reference · Stray_exit_statement · Silent_success_trap · Pipe_buffer_deadlock · Leak_sanitizer_frame_mismatch
制品交付簇 → Artifact_delivery_defect（Inherits from）
Downstream_artifact_missing_failure · Shared_volume_visibility_delay · Stale_archive_glob_collision · Dependency_version_artifact_missing
依赖获取簇 → Dependency_acquisition_defect（Inherits from）
Missing_remote_ref · Package_acquisition_fallback
工具链簇 → Build_toolchain_defect（Inherits from）
Build_environment_tool_defect · Build_tool_incompatibility
孤岛消除（See also）：Emptying → Removing，Filling → Placing
四、收敛后拓扑对比
维度
框架总数
域级抽象中层
平铺叶节点
孤岛框架
实例丢失
五、保持不变（已良好收敛）
Undeclared_symbol_missing_definition ⇐ Header_missing_include / Include_guard_collision 已是标准的"词汇父帧⇐细分叶"范式，未改动。
注：受提交接口约束（lu 需非空且在句中可定位），4 个上位帧各绑定了一枚极简锚定词（缺陷/交付/获取/工具链），但未落盘任何具体实例，语义上仍作为非词汇统筹节点。
```

* **知识底座调用链**:
```text
-
```

* **演进注记（测试指令 7 复盘）**:
  * **现象**: Agent 成功完成全局图谱自省，抽象出 4 个域级中层框架并将 11 个平铺细分帧无损聚拢，同时消除了 `Emptying`/`Filling` 两个种子孤岛。但执行中触发了 `commit_structured_knowledge_batch` 的底层代码接口校验约束——新建框架强制要求 `lu` 非空且在句中可定位，导致无法直接创建 `lex_units` 为空的纯非词汇框架（Agent 临时采用绑定极简虚词元“缺陷/交付/获取/工具链”且不落盘实例的方式绕过）。
  * **方案**: 保持“不改底层 Schema 校验复杂度”的轻量原则，在常驻写侧 SOP（`3.2.3` 与 `3.3`）中同步补充接口适配规则：明确创建非词汇上位统筹帧时，允许绑定 1 个高度抽象的泛化词元（如 `缺陷.n`、`场景.n`）作为占位锚点以通过接口非空校验，但严禁为其挂载任何具体业务实例（保持零实例纯统筹节点属性）。
---

## 附录
### knowledge-engine 领域知识底座 · 团队使用速查卡

#### 一、 核心架构定位（3 句原则）
1. **底座只存确定性轨道**：大模型提供通用智力，底座沉淀**私有因果状态机 + 可复用参数模具**，不存通用百科。
2. **读写物理双轨隔离**：排查/规划场景严格走**读侧只读链路**；仅在明确复盘沉淀时触发**写侧微批入库**。
3. **非词汇上位防膨胀**：宏观共性故障收敛至非词汇上位中层，具体报错代码与 URL 细节下沉至实例槽位 `resolved_entity`。

---

#### 二、 三大确定性命令锚点（日常 Prompt 快捷开关）

| 触发锚点（粘贴至指令末尾） | 适用场景 | 内部激活的确定性 SOP 链路 |
| :--- | :--- | :--- |
| **`[Knowledge_Engine::Read_Side_Causal_Tracing]`** | **线上报错排障 / 方案规划** | 一级实体反查 (`search_instances_by_entity`) -> 二级语义路由 (`list_available_frames`) -> 扩散前置依赖与槽位 (`explore_frame_context`) |
| **`[Knowledge_Engine::Micro_Batch_Placeholder_Ingestion]`** | **复盘经验 / 批量日志入库** | 3–5 条微批切片 -> `URL1/PARAM1` 占位过分词 (`prepare_extraction_candidates`) -> 四分支决策 -> 全量参数还原原子落盘 (`commit_structured_knowledge_batch`) |
| **`[Knowledge_Engine::Topology_Island_Governance]`** | **定期图谱体检 / 收敛治理** | 全局扫描 (`list_available_frames`) -> 识别平行叶节点 -> 建非词汇上位帧 -> 无损挂载正向关系边 (`link_frame_relations`) |

---

#### 三、 高频场景标准调用模板（复制即用）

1. **线上报错排障（直接粘贴原始堆栈）**
   > 构建流水线报如下错误，请结合历史经验定位根因并给出确定性修复参数：`[粘贴报错堆栈]` `[Knowledge_Engine::Read_Side_Causal_Tracing]`
2. **新任务/新流水线配置规划**
   > 我需要配置 `[具体模块/任务目标]` 的构建与交付流程，请输出前置依赖检查项与执行步骤。`[Knowledge_Engine::Read_Side_Causal_Tracing]`
3. **排障经验 / 文档批量沉淀入库**
   > 请读取 `[文档/日志路径]` 中的修复经验，按规范沉淀入知识底座。`[Knowledge_Engine::Micro_Batch_Placeholder_Ingestion]`
4. **新领域冷启动初始化（仅新建独立库时执行一次）**
   > `python seed_framenet.py -s "<framenet_v17路径>" -w "<工作区路径>" --frames Installing Getting Emptying Filling Building Placing Cause_change Removing`

