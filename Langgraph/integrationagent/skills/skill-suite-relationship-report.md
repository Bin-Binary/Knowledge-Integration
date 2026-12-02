# 技能套件关系分析报告

> 生成日期：2026-12-02
> 基于所有技能 SKILL.md 实际定义文件解析

---

## 一、总体架构

技能套件构成**三层架构**：基础设施层 → 业务应用层 → 输出展示层，通过知识库（code-kb）作为共享状态中枢进行协作。

```
┌─────────────────────────────────────────────────────────────────┐
│  输出展示层                                                      │
│  report-html · obsidian-markdown · okl-cli                      │
├─────────────────────────────────────────────────────────────────┤
│  业务应用层                                                      │
│  aci-task（作业流PDCA）· kc-task（知识库验证）· new-spec/          │
│  new-spec-with-okl · generate-pipeline-code                      │
├─────────────────────────────────────────────────────────────────┤
│  基础设施层（okl- 套件）                                          │
│  using-okl（路由）→ okl-query · okl-ingest · okl-update ·        │
│  okl-deep-analysis · okl-lint · okl-authoring                    │
└─────────────────────────────────────────────────────────────────┘
                         ↕
              ┌───────────────────┐
              │   code-kb 知识库    │  （Obsidian Markdown vault）
              │   共享状态中枢      │
              └───────────────────┘
```

---

## 二、技能分类与角色

### 2.1 基础设施层：okl- 套件（知识库生命周期管理）

| 技能 | 角色 | 触发方式 |
|------|------|----------|
| **using-okl** | 路由入口 + 路径解析 + 阶段编排 | 用户触发或被其他 skill 引用 |
| **okl-query** | 只读检索 | 用户直接触发 / 被业务 skill 调用 |
| **okl-ingest** | 首次建库 | 用户直接触发 |
| **okl-update** | 增量更新 | 用户直接触发 / 被 aci-submit、kc-submit 调用 |
| **okl-deep-analysis** | 深度分析 | 用户直接触发 / 被 okl-ingest 内部编排 |
| **okl-lint** | 健康检查 | 用户直接触发 / 被 okl-ingest 收尾推荐 |
| **okl-authoring** | 写作契约规范 | 被所有写入类 okl- skill 强制遵守 |
| **okl-cli** | 命令行文件操作 | 用户直接触发 |

### 2.2 业务应用层：流程编排与领域业务

| 技能 | 角色 | 触发方式 |
|------|------|----------|
| **aci-task** | 作业流 PDCA 调度器 | 用户触发（"执行任务""帮我做"等） |
| **aci-background** | 背景探索子 agent | 仅由 aci-task 调度 |
| **aci-anticipate** | 范围预测子 agent | 仅由 aci-task 调度 |
| **aci-execute** | 任务执行子 agent | 仅由 aci-task 调度 |
| **aci-checkpoint** | 校验检查子 agent | 仅由 aci-task 调度 |
| **aci-submit** | 知识沉淀子 agent | 仅由 aci-task 调度 |
| **kc-task** | 知识库验证调度器 | 用户触发（"验证知识库""kc验证"等） |
| **kc-section** | 切片采集子 agent | 仅由 kc-task 调度 |
| **kc-repeat** | 重复验证子 agent | 仅由 kc-task 调度 |
| **kc-checkpoint** | 校验对比子 agent | 仅由 kc-task 调度 |
| **kc-submit** | 验证沉淀子 agent | 仅由 kc-task 调度 |
| **new-spec** | 自主 SPEC 开发 | 用户直接触发 |
| **new-spec-with-okl** | 结合知识库的 SPEC 开发 | 用户直接触发 |
| **generate-pipeline-code** | 流水线代码生成 | 用户直接触发 |

### 2.3 输出展示层

| 技能 | 角色 | 触发方式 |
|------|------|----------|
| **report-html** | HTML 汇报报告生成 | 用户直接触发 |
| **obsidian-markdown** | Obsidian 语法规范 | 被 okl-authoring 引用 / 用户直接触发 |

---

## 三、调用关系图

### 3.1 okl- 套件内部关系

```
using-okl（路由入口）
  │
  ├── okl-query ──────────── 读知识库（只读）
  ├── okl-ingest ─────────── 建库
  │     ├──→ okl-authoring（强制遵守写作契约）
  │     ├──→ okl-deep-analysis（阶段8自动串行调度）
  │     │       ├──→ okl-authoring
  │     │       └──→ okl-query（回溯时只读）
  │     └──→ okl-lint（收尾推荐）
  ├── okl-update ─────────── 增量更新
  │     └──→ okl-authoring（强制遵守写作契约）
  ├── okl-deep-analysis ──── 深度分析
  │     └──→ okl-authoring
  ├── okl-lint ──────────── 健康检查
  │     └──→ okl-authoring（判定标准来源）
  └── okl-authoring ──────── 写作契约（被所有写入 skill 依赖）
        └──→ obsidian-markdown（Obsidian 语法底层）
```

**关键依赖**：

| 调用方 | 被调用方 | 关系性质 |
|--------|----------|----------|
| okl-ingest | okl-authoring | **强制遵守**：写入前必查 authoring references |
| okl-ingest | okl-deep-analysis | **阶段编排**：ingest 阶段8自动串行调度 deep-analysis |
| okl-ingest | okl-lint | **收尾推荐**：所有 deep-analysis 完成后推荐 lint |
| okl-update | okl-authoring | **强制遵守**：写入前必查 authoring references |
| okl-deep-analysis | okl-authoring | **强制遵守**：写入前必查 authoring references |
| okl-lint | okl-authoring | **判定标准**：检查项以 authoring references 为准 |
| okl-authoring | obsidian-markdown | **语法底层**：用 obsidian-markdown 处理 Obsidian 语法 |
| using-okl | 所有 okl-* | **路由调度**：根据用户意图路由到最小技能集 |

### 3.2 aci-task 作业流内部关系

```
aci-task（PDCA 调度器）
  │
  ├── Step 2: aci-background
  │     └──→ okl-query（查询知识库背景）
  │
  ├── Step 3: aci-anticipate
  │     ←── 读取 log-background.md
  │
  ├── Step 4: aci-execute
  │     ←── 读取 log-anticipate.md
  │
  ├── Step 5: aci-checkpoint
  │     ←── 读取 log-anticipate.md + log-execute.md
  │     │
  │     └── 未通过 → PDCA 循环（重调 anticipate → execute → checkpoint，最多3轮）
  │
  └── Step 7: aci-submit
        └──→ okl-update（知识沉淀到知识库）
```

**信息隔离约束**（aci-task 定义）：

| 阶段 | 允许读取 | 禁止读取 |
|------|----------|----------|
| aci-anticipate | log-background.md | log-execute.md, log-checkpoint.md |
| aci-execute | log-anticipate.md | log-background.md, log-checkpoint.md |
| aci-checkpoint | log-anticipate.md + log-execute.md | log-background.md，禁止额外推断 |

**PDCA 循环机制**：checkpoint 未通过 → 重调 anticipate（传入 execute 反馈）→ 重调 execute → 重调 checkpoint → 循环直至通过（最多3轮）

### 3.3 kc-task 知识库验证内部关系

```
kc-task（验证调度器）
  │
  ├── Step 2: kc-section
  │     └── 代码仓 git log 采集 → 生成切片 check-history/[repo]/[hash].md
  │
  ├── Step 3: kc-repeat（可并行 ≤5）
  │     ├──→ okl-query（查询知识库）
  │     ├──→ 探索目标代码仓（Glob/Grep/Read）
  │     └── **禁止**访问原始切片 [hash].md
  │
  ├── Step 4: kc-checkpoint
  │     ├── 读取 log-repeat.md（推导方案）
  │     ├── 读取原始切片 [hash].md（唯一允许突破隔离的环节）
  │     └── 逐文件对比 → 判定 满足/部分满足/不满足
  │
  └── Step 5: kc-submit
        ├── 读取 log-checkpoint.md（验证结果）
        ├── 向用户确认待更新知识
        └──→ okl-update（补充缺失知识）
```

**信息隔离约束**（kc-task 定义）：

| 阶段 | 允许访问 | 禁止访问 |
|------|----------|----------|
| kc-repeat | okl-query、AGENTS.md、目标仓、local-env.md | 原始切片 [hash].md、前面流程获取的信息 |
| kc-checkpoint | log-repeat.md + 原始切片 [hash].md | —（唯一突破隔离环节） |

### 3.4 跨套件协作关系

```
aci-task ────→ okl-query（aci-background 阶段）
         ────→ okl-update（aci-submit 阶段）

kc-task  ────→ okl-query（kc-repeat 阶段）
         ────→ okl-update（kc-submit 阶段）

new-spec-with-okl ──→ okl-query（探索阶段查询知识仓）
                 ──→ okl-update / okl-ingest（知识沉淀）

generate-pipeline-code ──→ okl-query（步骤1强制知识检索）

report-html ──→ okl-query（数据来源之一：从知识库查询指标数据）
```

---

## 四、数据流与共享状态

### 4.1 共享状态中枢：code-kb 知识库

```
              写入方向                          读取方向
  ┌──────────────────────┐         ┌──────────────────────┐
  │ okl-ingest           │ ──────→ │                      │ ──────→ okl-query
  │ okl-update           │ ──────→ │                      │ ──────→ aci-background
  │ okl-deep-analysis    │ ──────→ │     code-kb          │ ──────→ kc-repeat
  │ aci-submit(→update)  │ ──────→ │   （Obsidian vault）  │ ──────→ generate-pipeline-code
  │ kc-submit(→update)   │ ──────→ │                      │ ──────→ new-spec-with-okl
  └──────────────────────┘         └──────────────────────┘         └──────────────────────
```

### 4.2 任务状态流

- **aci-task**：`task/[YYYYMMDD]/log-{background,anticipate,execute,checkpoint,submit}.md`
- **kc-task**：`check-history/[代码仓名]/[hash].md` + `check-history/[YYYYMMDD]/log-{section,repeat,checkpoint,submit}.md`

### 4.3 知识库路径解析

所有 okl- 技能通过 `using-okl/scripts/okl.mjs resolve` 统一解析 `{kb-root}`，解析优先级：

1. 显式 `--kb-root` 参数
2. cwd 本身
3. `cwd/code-kb`
4. 最近祖先 `code-kb/`
5. workspace 子目录候选

---

## 五、联合使用场景

### 场景1：从零建立知识库并支撑作业

```
用户: "把仓库生成知识库"
  │
  ▼ using-okl 路由
  │
  ▼ okl-ingest + okl-authoring
  │   ├── 阶段1-7: 地形扫描→概览→子模块→流程发现→支撑页→视图层→双链/覆盖
  │   ├── 阶段8: 串行调用 okl-deep-analysis（逐流程深挖）
  │   └── 收尾: okl-lint 健康检查
  │
  ▼ 知识库可用
  │
  ▼ 用户: "帮我修改XX配置"
  │
  ▼ aci-task 调度
  │   ├── aci-background → okl-query 查知识库
  │   ├── aci-anticipate → 预测修改范围
  │   ├── aci-execute → 逐条执行
  │   ├── aci-checkpoint → 校验（未通过则 PDCA 循环）
  │   └── aci-submit → okl-update 沉淀经验
  │
  ▼ 知识库更新
```

### 场景2：知识库质量验证闭环

```
用户: "验证知识库"
  │
  ▼ kc-task 调度
  │   ├── kc-section → 采集代码仓历史提交切片
  │   ├── kc-repeat → 仅靠知识库推导修改方案（信息隔离）
  │   ├── kc-checkpoint → 对比推导方案 vs 原始 diff
  │   │   └── 判定：满足 / 部分满足 / 不满足
  │   └── kc-submit → 提炼缺失知识 → okl-update 补充
  │
  ▼ 知识库改进
  │
  ▼ 可再次运行 kc-task 验证改进效果
```

### 场景3：SPEC 开发 + 知识库联动

```
用户: "开发新领域操作规范"
  │
  ▼ new-spec-with-okl
  │   ├── 理解&规划 → okl-query 查知识库
  │   ├── 探索 → 按优先级迭代（知识库 > 代码仓 > 大模型知识）
  │   ├── 生成 → 实例 SPEC（spec-temp/）
  │   ├── 执行 → 实际操作并记录
  │   ├── 蒸馏 → 方法论 SPEC（spec/）
  │   └── 沉淀 → okl-update / okl-ingest 更新知识库
```

### 场景4：流水线代码生成 + 知识库驱动

```
用户: "修改流水线yaml"
  │
  ▼ generate-pipeline-code
  │   ├── 步骤0: 需求澄清
  │   ├── 步骤1: okl-query 强制检索知识库（禁止凭猜测改写）
  │   ├── 步骤2: 定位并下载代码
  │   ├── 步骤3: 按 references/spec/ 流程文档生成/修改代码
  │   ├── 步骤4: 验证（文件结构/引用完整性/语法/触发文件）
  │   └── 步骤5: 提交 MR
  │
  ▼ aci-task 可包裹上述流程实现 PDCA 闭环
```

### 场景5：报告生成 + 知识库数据源

```
用户: "生成数据报告"
  │
  ▼ report-html
  │   ├── 需求澄清（主题/数据来源/结构/时间口径）
  │   ├── 数据收集：okl-query 或用户提供
  │   ├── 结构规划 → 映射到模板组件
  │   ├── 生成报告（基于 references/report-template.html）
  │   └── 验证与交付
```

---

## 六、okl-authoring 的中枢地位

okl-authoring 是整个 okl- 套件的**写作宪法**，所有写入知识库的 skill 必须遵守其契约：

```
okl-authoring（写作契约）
  │
  ├── registry.yaml ────────── 结构唯一来源（页型/落点/视图/lint）
  ├── references/ ──────────── 写入前必查
  │   ├── view-model.md ────── 五视图定义
  │   ├── directory-contract.md 目录树与维护方式
  │   ├── frontmatter-schema.md frontmatter 唯一 schema
  │   ├── link-contract.md ─── 双链强制双向、影响分析传播边
  │   └── page-shapes.md ───── 页型索引表
  ├── templates/ ───────────── 页面结构单一来源
  │   └── {type}.template.md
  └── pipelines/ ───────────── 阶段编排定义
      ├── ingest/*.md
      ├── deep-analysis/*.md
      └── general/*.md
```

**不可妥协的约束**：

1. frontmatter 唯一来源 → `references/frontmatter-schema.md`
2. 双链强制双向 → `references/link-contract.md`
3. 增量写入约束 → 追加式写入为主，ingest 收尾 global-synthesis 例外
4. 源码证据诚实 → `sources` 用 durable 引用，证据不足标 `confidence: low`

---

## 七、okl-query 的只读边界

okl-query 是**唯一**的只读检索协议，被多个业务 skill 依赖：

| 依赖方 | 调用场景 | 只读边界 |
|--------|----------|----------|
| aci-background | 查询任务相关背景知识 | 严格遵守只读 |
| kc-repeat | 验证知识库指导能力 | 严格遵守只读 + 信息隔离 |
| generate-pipeline-code | 步骤1强制知识检索 | 严格遵守只读 |
| new-spec-with-okl | 探索阶段查询知识仓 | 严格遵守只读 |
| report-html | 从知识库获取指标数据 | 严格遵守只读 |

当 okl-query 发现知识缺口时，只输出 `knowledge_gaps` + `suggested_actions`，不擅自执行写入操作。

---

## 八、三大流程对比

| 维度 | aci-task（作业流） | kc-task（知识库验证） | okl-ingest（建库） |
|------|-------------------|----------------------|-------------------|
| 目标 | 执行具体工程任务 | 验证知识库指导能力 | 从源码仓生成知识库 |
| 流程 | 背景→预测→执行→校验→沉淀 | 切片→重复→对比→沉淀 | 8阶段串行 → deep-analysis → global-synthesis |
| 信息隔离 | anticipate/execute/checkpoint 三阶段隔离 | kc-repeat 严格隔离原始切片 | 子 agent 间串行隔离 |
| 知识库交互 | 读（background）+ 写（submit→update） | 读（repeat）+ 写（submit→update） | 只写（建库） |
| 闭环机制 | PDCA 循环（最多3轮） | 无循环（线性推进） | 阶段闸门 + exists 判完成 |
| 输出位置 | `task/[日期]/` | `check-history/[日期]/` | `code-kb/` |

---

## 九、技能联动矩阵

|  | okl-query | okl-ingest | okl-update | okl-deep-analysis | okl-lint | okl-authoring | okl-cli | obsidian-md | using-okl |
|---|---|---|---|---|---|---|---|---|---|
| **aci-background** | ● | | | | | | | | |
| **aci-submit** | | | ● | | | | | | |
| **kc-repeat** | ● | | | | | | | | |
| **kc-submit** | | | ● | | | | | | |
| **okl-ingest** | | | | ● | ● | ● | | | |
| **okl-update** | | | | | | ● | | | |
| **okl-deep-analysis** | | | | | | ● | | | |
| **okl-lint** | | | | | | ● | | | |
| **okl-authoring** | | | | | | | | ● | |
| **new-spec-with-okl** | ● | ● | ● | | | | | | |
| **generate-pipeline-code** | ● | | | | | | | | |
| **report-html** | ○ | | | | | | | | |

● = 直接调用依赖  ○ = 可选数据来源

---

## 十、总结

### 核心协作模式

1. **知识库生命周期**：`okl-ingest（建库）→ okl-update（增量更新）→ okl-lint（健康检查）`，由 `okl-authoring` 约束写作规范，`using-okl` 统一路由
2. **作业闭环**：`aci-task` 调度5阶段子 agent，通过 `okl-query` 读知识库 + `okl-update` 写知识库，PDCA 循环保证质量
3. **验证闭环**：`kc-task` 调度4阶段子 agent，信息隔离让 `kc-repeat` 仅靠知识库推导，`kc-checkpoint` 唯一突破隔离做对比，`kc-submit` 通过 `okl-update` 补缺失知识
4. **业务驱动**：`generate-pipeline-code` 强制先 `okl-query` 检索知识库再动手，`new-spec-with-okl` 结合知识库做 SPEC 开发，`report-html` 可从知识库提取数据

### 设计原则

- **单一来源**：okl-authoring 是所有写入规则的唯一来源，防止技能间 schema 漂移
- **信息隔离**：aci 子 agent 三阶段隔离、kc-repeat 严格隔离原始切片，确保校验客观性
- **只读边界**：okl-query 严格只读，知识缺口只报告不擅自补
- **共享状态**：code-kb 知识库是所有技能的唯一共享状态，技能间不直接通信
- **PDCA 闭环**：aci-task 内嵌 PDCA 循环机制，最多3轮自校正
