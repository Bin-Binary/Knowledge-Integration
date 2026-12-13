---
info_id: "info_3bbd5bb75a06e68a"
cognizer_id: "working_memory_agent"
topic: "execution_plan_v4"
source: "chat://runtime/sess_1nwttcw5mxltgx0a#execution_plan_v4"
trace_id: "tr_yv76jdgbmxlth06u"
---

# sess_1nwttcw5mxltgx0a (execution_plan_v4)

## 核心摘要

> [!abstract] 一句话摘要
> [execution_plan_v4] 来自 `chat://runtime/sess_1nwttcw5mxltgx0a#execution_plan_v4` 的原始符号切片。

## 原始切片明细

<!-- summary: 全局执行计划 v4（共 12 步）：按 okl-ingest 规程将 sources/infra 仓库首次抽 -->
{
  "goal": "按 okl-ingest 规程将 sources/infra 仓库首次抽取为 Obsidian 代码知识库：严格以 terrain → submodules → candidate-flows → repo-usecases → supplements → global-relate → backlinks → coverage → deep-dive → global-synthesis 的 requires 顺序推进（{kb-root} 由 okl.mjs resolve 定位，{repo}=infra），逐阶段产出各视图页面内容，最终由 workspace_builder 一次性落盘全部 kb 页面并综合重写 index.md 与 global/architecture/system-architecture.md，且写入前以 exists 闸门校验全部目标路径齐全。本轮为 Step #1 执行器参数异常（create_deep_agent() 不支持 include_general_purpose）后的塑性校准重规划，规避深层子代理注入，改为扁平单层原子步骤。",
  "plan_version": 4,
  "is_replan": true,
  "replan_count": 3,
  "steps": [
    {
      "step_id": 1,
      "description": "【terrain 阶段（含 kb-root 定位）】以只读方式读取 sources/infra 仓库：先用 okl.mjs resolve 定位 {kb-root} 与 {repo}=infra 的绝对路径，再完成 terrain 地块勘察——输出仓库顶层目录树（限深）、包/构建清单（package.json、pyproject/build.gradle/pom.xml、CMakeLists.txt 等）、README 与文档入口、语言与代码规模分布、部署与配置目录（如 deploy/、conf/、charts/、terraform/），以及可判定的业务边界初判。禁止任何写操作；禁止传递 include_general_purpose 等深层子代理扩展参数，使用单层扁平工具调用。",
      "assigned_node": "repo_explorer",
      "depends_on": [],
      "status": "pending"
    },
    {
      "step_id": 2,
      "description": "【submodules 阶段】基于 Step#1 的目录树与构建清单，识别 infra 仓库的逻辑子模块/服务边界：按目录聚合出入口文件、对外接口（HTTP/RPC/消息）、内部依赖与被依赖关系，产出 submodules 视图素材（每个子模块的名称、路径、职责、关键符号、上下游依赖），并给出子模块清单（后续补页面的锚点列表）。仅只读，不得修改任何文件。",
      "assigned_node": "repo_explorer",
      "depends_on": [
        1
      ],
      "status": "pending"
    },
    {
      "step_id": 3,
      "description": "【candidate-flows 阶段】以 Step#2 的子模块边界为骨架，按执行路径候选法扫描代码，提取 infra 的候选业务流程/执行链路（入口 → 编排 → 关键分支 → 外部调用 → 出参），对每条候选流标注证据（file:line 级符号引用）与置信度，过滤明显非业务的一次性脚本。产出 candidate-flows 视图素材与候选流清单（含推荐优先级），供后续 usecase 与 deep-dive 复用。",
      "assigned_node": "repo_explorer",
      "depends_on": [
        2
      ],
      "status": "pending"
    },
    {
      "step_id": 4,
      "description": "【repo-usecases 阶段】将 Step#3 的高优先级候选流升格为仓库级用例（repo-usecases 视图）：为每个用例写清触发场景、参与子模块、输入输出契约、前置条件与失败/降级路径，并校验每条用例均可回溯到源码证据（无证据的用例降级或剔除）。输出 usecase 页面素材与用例-子模块-证据的映射表，作为 backlinks 与 coverage 的输入。",
      "assigned_node": "repo_explorer",
      "depends_on": [
        3
      ],
      "status": "pending"
    },
    {
      "step_id": 5,
      "description": "【supplements 阶段】补齐知识库非流程类补充视图：配置与开关清单（env/config/yaml 键位及生效位置）、数据与存储契约（表/模型/索引/迁移）、部署与运行时（镜像/Chart/CI 任务）、外部依赖与版本约束、已知风险与局限（TODO/FIXME/HACK、弃用接口、超时与重试缺陷）。全部条目附源码证据与置信度/status 标注，产出 supplements 视图素材。",
      "assigned_node": "repo_explorer",
      "depends_on": [
        4
      ],
      "status": "pending"
    },
    {
      "step_id": 6,
      "description": "【global-relate 阶段】汇总 Step#1~#5 全部素材与证据，构建全局关系视图：子模块依赖矩阵、用例与子模块的双向引用关系、配置/数据对使用例的影响传播链、跨模块契约面（接口/消息/共享库），并输出 wikilink 关系清单（源页面 → 目标页面，含关系语义），供 backlinks 与最终落盘直接使用。",
      "assigned_node": "repo_explorer",
      "depends_on": [
        5
      ],
      "status": "pending"
    },
    {
      "step_id": 7,
      "description": "【backlinks 阶段】依据 Step#6 的 wikilink 关系清单，为每个计划页面计算入链与出链，生成双向链接契约表：确保每个子模块/用例/流程页面既有入链也有出链（无孤岛），标注需补齐的反向链接与需要建立 hub 页的节点（如 global/architecture/system-architecture.md 与 index.md 的汇聚入链）。产出 backlinks 视图素材与链接修补清单。",
      "assigned_node": "repo_explorer",
      "depends_on": [
        6
      ],
      "status": "pending"
    },
    {
      "step_id": 8,
      "description": "【coverage 阶段】按 okl-ingest 的覆盖度要求做核对：对照仓库真实目录/符号分布与已产出的子模块页、用例页、流程页清单，计算覆盖矩阵（已覆盖/部分覆盖/缺失），列出必须补页面的缺口清单，并确认每个页面具备 frontmatter 字段（title/type/sources/confidence/status）与至少一条源码证据，产出 coverage 视图素材与最终待落盘页面全集清单。",
      "assigned_node": "repo_explorer",
      "depends_on": [
        7
      ],
      "status": "pending"
    },
    {
      "step_id": 9,
      "description": "【deep-dive 阶段】对 coverage 矩阵中复杂度最高/风险最高的 2~3 条关键执行路径做逐阶段深挖：按源码顺序还原调用树（函数级）、关键数据结构与状态变化、异常与重试分支、性能与并发要点，输出 deep-dive 页面素材（含分阶段流程说明与 file:line 级证据链），并回填对子模块页与用例页需补充的细节结论。",
      "assigned_node": "repo_explorer",
      "depends_on": [
        8
      ],
      "status": "pending"
    },
    {
      "step_id": 10,
      "description": "【global-synthesis 阶段】综合 Step#1~#9 全部成果，撰写两份汇聚页的完整正文：① index.md（知识库导航：仓库定位、五视图入口、用例索引、阅读路径、覆盖率与状态声明）② global/architecture/system-architecture.md（分层架构、子模块职责与依赖矩阵、核心用例在架构中的落点、关键数据流与契约面、风险与演进建议）。同时汇总生成“页面落盘清单”：每个目标文件的相对路径 + 完整 markdown 正文（含 frontmatter 与 wikilink），严格遵循 obsidian-markdown 语法，保证 wikilink 目标名与 backlinks 契约一致。",
      "assigned_node": "general_chat_agent",
      "depends_on": [
        9
      ],
      "status": "pending"
    },
    {
      "step_id": 11,
      "description": "【exists 闸门预校验】在物理写盘前做只读闸门检查：重新执行 okl.mjs resolve 确认 {kb-root} 实际路径与目录形态，将 Step#8 的页面全集与 Step#10 的落盘清单做差集比对，逐一核验目标文件（含 index.md、global/architecture/system-architecture.md、各视图页面）是否存在于清单、路径命名是否合规、wikilink 目标是否均可解析、frontmatter 必填字段是否齐全、有无重复或空正文；输出 PASS/FAIL 结论与需修正项清单（FAIL 项须给出明确修正指令以便写入节点直接执行）。",
      "assigned_node": "repo_explorer",
      "depends_on": [
        10
      ],
      "status": "pending"
    },
    {
      "step_id": 12,
      "description": "【落盘汇聚（最终节点）】依据 Step#10 的落盘清单与 Step#11 闸门报告的修正指令，在 {kb-root} 下物理创建/写入全部 kb 页面：terrain、submodules、candidate-flows、repo-usecases、supplements、global-relate(关系页)、backlinks 相关页、coverage 页、deep-dive 页，并综合重写 index.md 与 global/architecture/system-architecture.md；统一补齐 frontmatter（title/type/sources/confidence/status）与双向 wikilink，保证无孤岛、无断链、无空页。写入完成后自查文件确实落盘（逐文件 exists 复核），输出落盘文件清单与闸门复核结果。",
      "assigned_node": "workspace_builder",
      "depends_on": [
        10,
        11
      ],
      "status": "pending"
    }
  ]
}

## 遗留问题
- 待 3.2 阶段提炼概念节点与跨切片关联

---
**归属架构**：[[Unclassified_Architecture]]
