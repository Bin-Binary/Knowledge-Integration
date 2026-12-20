# `components/internal_knowledge` — 框架语义驱动的知识底座（Frame-Semantic Knowledge Layer）

> **架构状态**：v1.0（基于 FrameNet v17 语义原语重构完成）  
> **核心定位**：离线/异步领域知识沉淀（`Acquisition ➔ Organization ➔ Storage`） + 运行期零 LLM 毫秒级静态认知前缀编译器（`Activation`） + 独立轻量化运行时记忆子包（`memory/`）。

---

## 1. 核心架构与目录拓扑

本组件采用**“代码高度内聚 + 数据卷物理隔离 + 读写职责正交”**设计，所有核心模块单文件严格控制在 `<= 220` 行：

```text
components/internal_knowledge/
├── README.md                           # 本文档：架构契约、调用 API 与全仓集成指南
├── config.py                           # 强类型配置加载器（锚定 REPO_ROOT 解析路径，支持环境变量覆盖）
├── config/
│   └── frame_knowledge.yaml            # 内聚默认配置（vault_root、nltk_data_dir、计分权重与收敛阈值）
├── schemas/
│   ├── frame.py                        # FrameDefinition / FrameElement / FrameOutgoingRelation / 8种主动正向关系
│   ├── lifecycle.py                    # DeletePolicy / FrameInUseError / HealthReport
│   ├── pipeline_envelope.py            # 三阶构建流水线传输载体（采集 -> 组织 -> 存储）
│   ├── information.py                  # L2 离散原文切片模型（保留）
│   └── source_uri.py                   # 强类型数据源定位符（保留）
├── acquisition/                        # 【Phase 1 采集】代码 AST/Shell/文本切片器（保留，已移除 gap_router）
├── organization/                       # 【Phase 2 组织】3.1 启发式+LLM 质量快筛 + 3.2 FrameExtractor
├── storage/                            # 【Phase 3 存储与治理】SSOT 事实源管理
│   ├── frame_vault_storage.py          # 统一存储门面（单写者锁 + Copy-on-Write 无锁内存快照）
│   ├── framenet_seeder.py              # 按需从 nltk.corpus.framenet 懒加载原生种子框架
│   ├── frame_updater.py                # 更新四场景（U1原地丰富 / U2裂变迁移 / U3防环校准 / U4源变更GC）
│   ├── frame_deleter.py                # 删除四场景（D1叶子删除 / D2重挂载与剪边 / D3切片级联 / D4种子保护）
│   ├── vault_integrity.py              # 启动期/周期健康自愈检查（verify_integrity）
│   └── vault_query.py                  # Q2 原文惰性水合 / Q3 双向拓扑探索 / Q4 注册表检索
├── activation/                         # 【Phase 4 运行期激活】零 LLM 静态认知前缀编译引擎
│   ├── models.py                       # NormalizedQuery / ScoredFrameEntry / ActivationResult
│   ├── registry.py                     # 三槽位自发现插件中心（NORMALIZE / CONVERGE / RENDER）
│   ├── prefix_compiler.py              # 统一激活编排门面（支持单次调用动态热替换算子）
│   └── plugins/
│       ├── bilingual_normalizer.py     # 标识符拆分 + alias_map + WordNet词形还原 + 中文精确/Bigram
│       ├── four_step_converger.py      # 双轨计分 + 共振加成 + 四步收敛（0.55/0.65/父子吞并/Top-3）+ 向量兜底
│       └── markdown_renderer.py        # 单向出边白名单 BFS 扩散 + L0/L1 静态认知前缀渲染
└── memory/                             # 【独立运行时记忆子包】与全局知识库物理隔离
    ├── session_pool.py                 # 会话级瞬态工作记忆（纯本地 Markdown/JSONL，不依赖 FrameVaultStorage）
    ├── user_store.py                   # L3 用户级事件溯源与折叠画像（原样保留）
    └── ops/promote_op.py               # 唯一写回桥梁：将验真会话切片异步提炼为 status="draft" 候选框架
```

### 外置运行时数据卷（与代码仓物理隔离）
```text
../workspace/
├── knowledge_vault/frame_vault/        # 全局长期知识库事实源（SSOT）
│   ├── frame_index.json                # 自动派生的全局轻量注册表（丢失可全量自愈重建）
│   ├── alias_map.json                  # 可选领域硬缩写/同义词映射表
│   ├── .trash/                         # 删除阶段的软删除安全回收站
│   ├── information/                    # L2 离散原文事实切片（info_<hash>.md）
│   └── frames/                         # L1 高内聚认知框架（<FrameName>.json，内聚 FE + LU + 出边）
└── resources/nltk_data/                # 精简离线语料（仅需 wordnet + omw-1.4 + framenet_v17）
```

---

## 2. 上游系统集成规范（四条消费与生产通道）

下游系统（LangGraph 规划/执行节点、`infra/tools/`、后台任务）**严禁直接操作底层存储文件或旧版 `LocalMarkdownStorage`**，统一按以下四条通道接入：

### 通道 A：LangGraph 规划与执行前置自动增强（被动消费 · `<5ms`）
在规划节点（Planner）与执行节点（Worker）组装 `System Prompt` 前，同进程调用 `PrefixCompiler.activate_prefix(query)`：
* 若 `result.is_activated == True`：将 `result.rendered_prefix` 拼接至 `System Prompt` 头部（提供 L0 字节级共享骨架 + 激活框架的 `Core FEs` 必填槽位约束 + 背景框架摘要 + 关联 `source_info_ids` 句柄）。
* 若 `result.is_activated == False`：静默跳过，零上下文污染。

### 通道 B：`infra/tools/` 极简工具集集成（主动消费 · 零目录膨胀）
在 `infra/tools/` 下仅维护 **1 个薄适配文件**（`infra/tools/frame_knowledge_tools.py`，`<= 120` 行），暴露 **3 个粗粒度工具**注册至 `AggregatedToolRegistry`：
1. **`knowledge__read_refs(info_ids: List[str]) -> str`**：二阶按需水合，调用 `storage.load_contents(info_ids)` 拉取高保真原文代码/文档切片。
2. **`knowledge__inspect(target: str, mode: Literal["frame", "catalog"] = "frame") -> str`**：调用 `storage.inspect_frame()` 或 `storage.search_catalog()` 查看框架槽位详情、上下游拓扑（含 `See also` 边界）或全局目录。
3. **`knowledge__manage(action: Literal["create_from_prompt", "ingest_uri", "enrich", "delete", "verify"], payload: Dict[str, Any]) -> str`**：统一知识生产与运维入口（支持自然语言指令建框、指定源码路径抽取沉淀、增量丰富、安全删除及健康检查）。

### 通道 C：运行时记忆与后台知识沉淀解耦契约
1. **工作记忆不写长期库**：`memory/session_pool.py` 仅管理 `../workspace/runtime_memory/{session_id}/` 下的瞬态笔记与检查点，禁止向全局 `frame_vault` 直写数据。
2. **异步候选晋升（`promote_op.py`）**：任务验真成功（`TaskVerifiedSuccessEvent`）后，后台异步调用 `FrameExtractor` 提炼经验并写入全局 `frame_vault`，**强制标记 `status="draft"`**（运行期 `activate_prefix` 默认 `include_draft=False`，经人工或周期校验升级为 `"verified"` 后才进入生产激活）。

### 通道 D：离线原生 XML 单向导出（兼容外部浏览器）
通过离线脚本 `scripts/export_framenet_xml.py` 遍历 `frames/*.json`，单向编译生成符合 FrameNet v17 XSD 的 `frame/*.xml`、`frameIndex.xml` 与 `frRelation.xml`，供原生标注工具或网页直达渲染使用。

---

## 3. Coding Agent 全仓自主集成调研与改造清单

执行全仓集成时，请按以下顺序检索并完成适配（严格遵守单文件 `<= 220` 行规范）：
1. **补齐 Phase 4 缺失胶水组件**：
   * 实现 `organization/plugins/frame_extractor.py`（嵌入手册第 2 章拆分/合并准则，支持**自然语言一句话建框**与**源码切片抽取建框**双模式）。
   * 重写 `internal_knowledge_engine.py` 与 `factory.py`，收敛为 `acquire -> organize -> save` 三阶构建流水线 + `activate_prefix` 查询门面。
2. **解耦 `memory/` 子包对旧存储的依赖**：
   * 全局搜索 `LocalMarkdownStorage` 的残留引用，将 `memory/session_pool.py` 替换为轻量化本地 Markdown 读写器，更新 `memory/ops/promote_op.py` 对接新引擎并默认写入 `status="draft"`。
3. **接入 `infra/tools/` 与协议层**：
   * 在 `protocols/` 定义 `FrameKnowledgeProtocol`，在 `infra/tools/frame_knowledge_tools.py` 实现上述 3 个粗粒度工具并注册到工具聚合中心。
4. **全仓回归验证**：
   * 运行 `pytest` 验证全仓库测试套件绿灯，确认无任何残留的对已删除模块（`application/`、`schemas/artifacts/`、`LocalMarkdownStorage`）的导入报错。
