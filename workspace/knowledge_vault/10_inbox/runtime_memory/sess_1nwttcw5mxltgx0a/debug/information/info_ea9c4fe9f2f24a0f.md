---
info_id: "info_ea9c4fe9f2f24a0f"
cognizer_id: "working_memory_agent"
topic: "execution_plan_v1"
source: "chat://runtime/sess_1nwttcw5mxltgx0a#execution_plan_v1"
trace_id: "tr_yv76jdgbmxlth06u"
---

# sess_1nwttcw5mxltgx0a (execution_plan_v1)

## 核心摘要

> [!abstract] 一句话摘要
> [execution_plan_v1] 来自 `chat://runtime/sess_1nwttcw5mxltgx0a#execution_plan_v1` 的原始符号切片。

## 原始切片明细

<!-- summary: 全局执行计划 v1（共 18 步）：按 okl-ingest 规程（阶段编排由 okl-authoring/ -->
{
  "goal": "按 okl-ingest 规程（阶段编排由 okl-authoring/registry.yaml 的 pipelines.ingest 驱动）将 sources/infra 仓库首次抽取为 Obsidian 代码知识库：先跑 okl.mjs resolve 定位 {kb-root}（无既有库时为 {cwd}/code-kb），{repo} 机械取 sources/infra 的最后一级目录名 infra；随后严格按 terrain → submodules → candidate-flows → repo-usecases → supplements → global-relate → backlinks → coverage → deep-dive → global-synthesis 的 requires 顺序推进，每阶段用 pipeline status/next 取指令、scaffold 取骨架后 Write 落盘，最终实打实综合重写 index.md 与 global/architecture/system-architecture.md，使知识库整体视图通过 exists 闸门。",
  "plan_version": 1,
  "is_replan": false,
  "replan_count": 0,
  "steps": [
    {
      "step_id": 1,
      "description": "【ingest/terrain + 前置定位】先跑 `node {using-okl-skill-root}/scripts/okl.mjs resolve` 定位 {kb-root}：found:false + source:default 时直接取返回值绝对路径（默认 {cwd}/code-kb）；source:ambiguous 才需在产出中标注待用户选择；同时确认 {repo} = 'infra'（机械取 sources/infra 最后一级目录名，不自行改名）。然后执行 terrain stage：`pipeline status --repo infra` 看进度、`pipeline next --repo infra` 取 instruction，读 pipelines/general/input-consume.md 与 pipelines/ingest/terrain.md 后做信号驱动地形扫描——先读顶层目录 + manifest/构建文件（CMakeLists.txt、Makefile、conanfile.*、vcpkg.json、BUILD、README、package.json、go.mod、Cargo.toml、pyproject.toml、pom.xml、build.gradle、Dockerfile）再沿源码根深入，跳过 vendor/node_modules/build/dist/third_party/.git；C/C++ 仓的 generated/ 要读其中的协议标识、service 接口、message/enum 定义与 dispatch 元数据。最后 `scaffold overview --repo infra`、`scaffold architecture --repo infra` 取骨架，填好 Write 到 scaffold 打印的绝对路径，产出 repos/infra/overview.md（本仓定位、职责边界、上下文与依赖边界）与 repos/infra/architecture.md（逻辑视图 + 仓库路由链向 overview/submodules/flows/contracts/data-models，含一张 mermaid graph/flowchart TD 架构图）。",
      "assigned_node": "workspace_builder",
      "depends_on": [],
      "status": "pending"
    },
    {
      "step_id": 2,
      "description": "【模块边界勘察与 topic 切分（submodules 前置）】基于 step1 的仓库形状，扫核心模块目录，读 index/barrel/export 与公共接口，梳理模块间 import/include/注册依赖；据此定出 submodules 的 {topic} 候选清单并写入工作记忆供后续并行分发。切分硬规则：只切本仓源码树内的职责单元，外部依赖/第三方库/其它仓的 module 一律不建 submodule（归 api-depend.md，import/注册关系只记 depends-on 边）；{topic} 尽量中文命名，不照抄源码英文模块名/类名/目录名（如 auth_module→「鉴权模块」）。产出每个 topic 的：中文 topic 名、源码线索路径、职责一句话、依赖的其它 topic。",
      "assigned_node": "workspace_builder",
      "depends_on": [
        1
      ],
      "status": "pending"
    },
    {
      "step_id": 3,
      "description": "【submodules 并行扇出 A】严格按 pipelines/ingest/submodules.md 规则，为分配的 topic 组生成完整六件套 repos/infra/submodules/{topic}/（overview、api-both、feature-coupling、constrains、data-models、state-transition）。执行铁律：同一 topic 内六件必须单件闭环串行——`scaffold submodule --repo infra --topic {topic} --member {member}` → 读模板结构 → 按源码证据填正文 → Write 到 scaffold 打印的绝对路径（原样使用，不与 cwd 拼接）→ 核对正文符合模板结构，确认后才进入下一件；严禁并行 scaffold 或并行 Write 多个成员/多个 topic 的骨架。无对象状态机则整份删除 state-transition.md，不留占位空文件。每个结论标注 sources（path:func()，不带行号）与 confidence，证据不足标 low 不编造；frontmatter depends-on + 正文双链记录子模块依赖。写前必读 okl-authoring/references/ 的 page-shapes.md、frontmatter-schema.md、link-contract.md、directory-contract.md。",
      "assigned_node": "workspace_builder",
      "depends_on": [
        2
      ],
      "status": "pending"
    },
    {
      "step_id": 4,
      "description": "【submodules 并行扇出 B】同 step3 的规程与铁律，处理另一批 topic 的完整六件套（单 topic 内六件串行单件闭环、中文 topic 命名、depends-on 双链、中文正文 + 代码标识符保留原文）。与 step3 无依赖关系，两边 topic 集合互不重叠。",
      "assigned_node": "workspace_builder",
      "depends_on": [
        2
      ],
      "status": "pending"
    },
    {
      "step_id": 5,
      "description": "【submodules 并行扇出 C】同 step3 的规程与铁律，处理第三批 topic 的完整六件套；若 step2 定出的 topic 总数少于三批则可缩减本步范围，但不得与 step3/step4 的 topic 重叠、不得把同一 topic 拆给多个步骤。",
      "assigned_node": "workspace_builder",
      "depends_on": [
        2
      ],
      "status": "pending"
    },
    {
      "step_id": 6,
      "description": "【candidate-flows stage】`pipeline next --repo infra` 取 pipelines/ingest/candidate-flows.md 指令，通读源码识别全部业务流程（不止地形扫描，业务流程发现按 okl-ingest/references/ 的 general-flow-discovery.md 或 c-cpp-flow-discovery.md 方法执行），`scaffold candidate-flow --repo infra` 取骨架后产出 repos/infra/candidate-flow.md：全量已识别流程清单，含每个流程的入口/接口证据、分析顺序（编号）、状态列（初始非「已深挖」）。此文件是后续 deep-dive 的唯一追踪表，不允许漏记已识别流程。完成后校验 exists 闸门（文件落盘即自动判 done）。",
      "assigned_node": "workspace_builder",
      "depends_on": [
        3,
        4,
        5
      ],
      "status": "pending"
    },
    {
      "step_id": 7,
      "description": "【repo-usecases stage】`pipeline next --repo infra` 取 pipelines/ingest/repo-usecases.md 指令，按仓库对外行为场景逐场景写 repos/infra/usecases/{title}.md（一场景一文件，type: repo-usecase，模板用 scaffold repo-usecase 获取）。场景来源为 step6 的 candidate-flow 清单与 overview 的职责边界，不臆造不存在的场景；frontmatter 走 frontmatter-schema.md 的 Tier1 必备字段，sources 用无行号的 path:func()。本 stage 完成判定为 instructionSelfReport，写完需按指令自检并在报告中如实上报完成情况（不可用空文件或占位内容蒙过判断）。",
      "assigned_node": "workspace_builder",
      "depends_on": [
        6
      ],
      "status": "pending"
    },
    {
      "step_id": 8,
      "description": "【supplements 并行扇出 A（契约与接口组）】按 pipelines/ingest/supplements.md + pipelines/general/input-consume.md 指令，产出本仓契约视图两页：repos/infra/api-surface.md（对外提供的接口面）与 repos/infra/api-depend.md（本仓依赖的外部接口与第三方/跨仓组件——submodules 阶段剔除的外部依赖全部归入此页）。各自先 scaffold 取骨架再 Write；接口条目须带源码证据（path:func()，不带行号），对端不明标 status: partial / confidence: low，不编造对端。",
      "assigned_node": "workspace_builder",
      "depends_on": [
        7
      ],
      "status": "pending"
    },
    {
      "step_id": 9,
      "description": "【supplements 并行扇出 B（数据结构与规格组）】按同一 supplements 指令，产出 repos/infra/data-models.md（仓内核心数据结构）与 repos/infra/specifications.md（规格/可配置项/特性开关）；复用 step1/step3-5 已核验的模块与数据结构认知，避免重复全量扫描。scaffold 取骨架后填正文再 Write，字段与枚举以 okl-authoring/references/frontmatter-schema.md 为准。",
      "assigned_node": "workspace_builder",
      "depends_on": [
        7
      ],
      "status": "pending"
    },
    {
      "step_id": 10,
      "description": "【supplements 并行扇出 C（约束/资源/人机接口组）】按同一 supplements 指令，产出 repos/infra/constraints.md（设计约束与原则）、repos/infra/glossary.md（仓内术语→链接索引）、repos/infra/resource-analysis.md（资源占用分析）、repos/infra/human-interfaces.md（CLI/MIB/SNMP 等人机接口）。scaffold 取骨架后填正文再 Write；glossary 的术语条目须链到已落盘的 submodule/flow/overview 页面，保持双向可达。",
      "assigned_node": "workspace_builder",
      "depends_on": [
        7
      ],
      "status": "pending"
    },
    {
      "step_id": 11,
      "description": "【global-relate stage】`pipeline next --repo infra` 取 pipelines/ingest/global-relate.md 指令并执行：基于已落盘的 architecture/overview/submodules/supplements 建立跨页关系——提取 global/domains/（业务域概念字典）、global/contracts/（跨边界契约，一次定义被多 flow 引用）、必要时 global/use-cases/（跨仓端到端场景，编排+链接为主）页面，用 scaffold 取对应模板后 Write。严格遵守 links-contract 双向闭环：producer/consumer/depends-on 图边必须存在且两边可达，contract 页需链到 repo 页/submodule 页/flow 页（registry.yaml 的 needLink: repos/ 规则）。本 stage 为自检型，处理完后 `pipeline done global-relate --repo infra`。",
      "assigned_node": "workspace_builder",
      "depends_on": [
        8,
        9,
        10
      ],
      "status": "pending"
    },
    {
      "step_id": 12,
      "description": "【backlinks stage】`pipeline next --repo infra` 取 pipelines/ingest/backlinks.md 指令，补齐反向链接使所有强制双向关系可达（正文 wikilinks 是唯一真相源，frontmatter 关系字段只是投影）：逐页检查新页至少一条入链或为有意入口页，修复单向边、断链、缺失 depends-on 反向记录，不覆盖人工内容、以追加/合并方式修正。完成后 `pipeline done backlinks --repo infra`。",
      "assigned_node": "workspace_builder",
      "depends_on": [
        11
      ],
      "status": "pending"
    },
    {
      "step_id": 13,
      "description": "【coverage stage】`pipeline next --repo infra` 取 pipelines/ingest/coverage.md 指令，`scaffold coverage` 取骨架后产出 global/architecture/coverage.md（工作区唯一、只追加）：记录本次 ingest 的覆盖范围、各视图覆盖深度、待接合边与盲区、低置信度区域。exists 闸门：文件落盘即判 done。",
      "assigned_node": "workspace_builder",
      "depends_on": [
        11
      ],
      "status": "pending"
    },
    {
      "step_id": 14,
      "description": "【deep-dive 并行扇出 A】按 pipelines/ingest/deep-dive.md 规则，对 candidate-flow.md 中分配的流程名「{流程A}」执行完整 deep-analysis：必须自己调用 okl-deep-analysis skill 驱动过程——`pipeline next --repo infra --pipeline deep-analysis --topic {流程A} --kb-root {kb-root}` 逐步取 stage 指令，一次只做一件、不并行不批量铺开六件，始终配合 okl-authoring 写笔记；产出 repos/infra/flows/{流程A}/ 六件套（调用树、主干流程、分支主题可多个、跨边界数据流、数据结构、自查报告）。严禁因流程看似简单就手写流程页替代或跳过某几件。完成后把 candidate-flow.md 中该行状态翻「已深挖」——翻状态必须与六件文件夹实际存在对应，否则 pipeline 会把 deep-dive 原样退回。",
      "assigned_node": "workspace_builder",
      "depends_on": [
        12,
        13
      ],
      "status": "pending"
    },
    {
      "step_id": 15,
      "description": "【deep-dive 并行扇出 B】同 step14 规则，对分配到的流程名「{流程B}」执行完整 deep-analysis，产出 repos/infra/flows/{流程B}/ 六件套并翻转该行状态。一条流程只由一个步骤负责，不与 step14/16 重叠；入口/协议对端找不到时在契约页标 status: partial 不编造；若发现流程边界与其它流程高度重叠、难以切分，则在产出中明确提出待主流程裁定，不强行续写。",
      "assigned_node": "workspace_builder",
      "depends_on": [
        12,
        13
      ],
      "status": "pending"
    },
    {
      "step_id": 16,
      "description": "【deep-dive 并行扇出 C】同 step14 规则，对分配到的流程名「{流程C}」执行完整 deep-analysis，产出 repos/infra/flows/{流程C}/ 六件套并翻转该行状态。若 step6 的 candidate 流程数不足三批，则本步按实际剩余流程执行或并入 step14/15 的范围说明，不得重复处理已被其它步骤认领的流程。",
      "assigned_node": "workspace_builder",
      "depends_on": [
        12,
        13
      ],
      "status": "pending"
    },
    {
      "step_id": 17,
      "description": "【deep-dive 收尾与机械校验】跑 `pipeline status --repo infra` 核对 deep-dive 是否全部 done：逐行比对 candidate-flow.md 的「状态」与 repos/infra/flows/ 下实际文件夹，凡记「已深挖」却缺六件的行必须补跑 okl-deep-analysis 补齐（不能靠手写状态或直接写流程页蒙混）；顺带核对 submodules 与 supplements 各 produces 产物齐全、无占位空文件、state-transition.md 无对象时已删除而非留空。发现缺失按对应 stage 的 instruction 补写，完成后报告 stage 完成矩阵。",
      "assigned_node": "workspace_builder",
      "depends_on": [
        14,
        15,
        16
      ],
      "status": "pending"
    },
    {
      "step_id": 18,
      "description": "【global-synthesis stage｜最终汇聚落盘】按 pipelines/ingest/global-synthesis.md 三步执行：① 重读当前库骨架——repos/infra/overview.md、architecture.md、global/domains/、global/contracts/、global/use-cases/、candidate-flow.md 与已深挖的 repos/infra/flows/、global/architecture/coverage.md（覆盖深度、待接合边、盲区）；② 综合重写 index.md（首次先 `scaffold index --title {知识库标题}` 取骨架）：写成叙事型知识全貌预览——覆盖了哪些业务与系统、核心业务域、核心流程、跨边界契约，链接只作导航、叙事为主体，不生成依赖图/影响范围等 query 即时推导的派生数据，不得遗漏本次新增的 infra 仓；③ 综合重写 global/architecture/system-architecture.md（首次 `scaffold system-architecture` 取骨架）：系统架构叙事 + 架构图，回答各系统在架构上如何咬合，单仓时描述该系统自身架构组织，不把局部当全局、不编造未接合对端。两份内容均须从已沉淀的可追溯事实综合而来。这是 ingest 唯一允许对既有工作区页做综合重写的 stage，严禁只建两个空文件骗过 exists 闸门。最后 `pipeline status --repo infra` 确认全部 stage done 并输出交付总结。",
      "assigned_node": "workspace_builder",
      "depends_on": [
        17
      ],
      "status": "pending"
    }
  ]
}

## 遗留问题
- 待 3.2 阶段提炼概念节点与跨切片关联

---
**归属架构**：[[Unclassified_Architecture]]
