# 域内知识库引擎（internal_knowledge）

## 1. 定位

域内知识库构建与检索组件，实现**问题驱动的闭环知识管线**：从数据源采集原始切片，经四阶信息密度递增加工转化为结构化知识图谱，持久化落盘并支持加权记忆召回，最终以问题求解闭环为核心驱动全链路运转。

对外统一门面：`create_default_knowledge_engine()` → `InternalKnowledgeEngineProtocol`。

## 2. 闭环架构

```
[初始化 PipelineEnvelope(problem)]
    ➔ 【存储.retrieve】检索已有知识填充 resolutions
    ➔ 【运用.resolve】评估求解
        ├── 命中且解决 (outcome=SUCCESS) ➔ 输出 resultant_situation，闭环结束
        └── 存在知识缺口 (remaining_gap)
                ➔ 【采集.acquire】补充切片至 raw_infos
                ➔ 【组织.organize】加工并填充 labels / relations / complexes
                ➔ 【存储.save】持久化落盘并记录 storage_receipts
                ➔ 重新触发【存储.retrieve ➔ 运用.resolve】直至问题闭合
```

核心思想：**依赖倒置（DIP）** — 协议层仅约束业务接口与数据流转契约，与具体采集工具、推理算子及持久化引擎完全隔离；全链路以 `PipelineEnvelope`（黑板模式）作为唯一通用传输载体，各实现以适配器形态插件化挂载。

## 3. 四大环节一览

| # | 环节 | 协议 | 核心职责 |
|---|------|------|----------|
| 1 | **运用 (Application)** | `KnowledgeApplicationProtocol` | 记忆检索与问题求解，驱动闭环；产出 `outcome` / `resultant_situation` 或 `remaining_gap` |
| 2 | **采集 (Acquisition)** | `KnowledgeAcquisitionProtocol` | 按 `SourceURI` 路由截取原子符号切片，追加 `raw_infos` |
| 3 | **组织 (Organization)** | `KnowledgeOrganizationProtocol` | 四阶递增加工：评估过滤→特征提取→关系建模→本体聚拢 |
| 4 | **存储 (Storage)** | `KnowledgeStorageProtocol` | 多后端持久化（`save`）与加权记忆召回（`retrieve`） |

## 4. 目录结构

```
internal_knowledge/
├── __init__.py                        ← 对外统一门面（导出核心协议与工厂）
├── README.md                          ← 本文件
├── factory.py                         ← 总控引擎装配工厂（DIP + OCP）
├── internal_knowledge_engine.py       ← 闭环编排器（迭代控制 + 降级保护）
├── protocols.py                       ← 全链路协议定义（7 个 runtime_checkable Protocol）
├── utils.py                           ← 纯函数工具集（ID 生成 / 行号解析 / 窗口切片 / 路径安全）
│
├── acquisition/                       ← 【采集】环节
│   ├── composite_acquirer.py          ←   组合式调度器（复合键路由 + 并发控制）
│   ├── registry.py                    ←   处理器注册中心（@register 装饰器 + 依赖注入）
│   ├── workspace_gap_router.py        ←   缺口路由器（LLM 驱动的数据源自动定位）
│   ├── handlers/                      ←   源类型处理器
│   │   ├── generic_text_handler.py    ←     通用文本兜底 (FILE/REPO, "*")
│   │   ├── python_source_handler.py   ←     Python 源码入场 (FILE/REPO, ".py")
│   │   ├── shell_script_handler.py    ←     Shell 脚本 (FILE/REPO, ".sh"/".bash")
│   │   └── py_slice_strategies/       ←     Python AST 切片子策略
│   └── README.md
│
├── application/                       ← 【运用】环节
│   ├── llm_applicator.py              ←   LLM 驱动的问题求解器
│   └── guarded_applicator.py          ←   守卫装饰器（统一校验/日志/异常收口）
│
├── organization/                      ← 【组织】环节
│   ├── organizer.py                   ←   四阶流水线编排器（评估→提取→建边→聚拢）
│   ├── factory.py                     ←   四阶算子装配工厂（按签名自动注入）
│   ├── registry.py                    ←   组织算子注册中心
│   ├── plugins/                       ←   四阶算子实现
│   │   ├── info_evaluator.py          ←     3.1 信息密度评估过滤
│   │   ├── label_extractor.py         ←     3.2 特征提取（LLM 驱动）
│   │   ├── relation_builder.py        ←     3.3 关系建模（LLM 驱动）
│   │   └── ontology_clusterer.py      ←     3.4 本体聚拢（LLM 驱动）
│   └── heuristics/                    ←   启发式评估规则（代码/文件类型快速通道）
│
├── storage/                           ← 【存储】环节
│   ├── base_storage.py                ←   通用抽象基类（3层生命周期 × 4层粒度矩阵）
│   ├── local_markdown_storage.py      ←   本地 Markdown 适配器（Obsidian 风格）
│   └── writers/                       ←   四层 Markdown 物化视图写入器
│
└── schemas/                           ← 领域数据模型
    ├── source_uri.py                  ←   采集源定位符（7 种 SourceScheme + URI 规范）
    ├── information.py                 ←   原始信息切片（L1，最细粒度不可变载体）
    ├── labeling.py                    ←   概念节点标注（L2，可检索分类标签）
    ├── relating_concepts.py           ←   语义关系边（L3，有向语义网络）
    ├── ontology.py                    ←   知识闭环体（L4，高内聚本体聚簇）
    ├── resolve_problem.py             ←   问题求解契约（问题→方案→结果/缺口）
    ├── pipeline_envelope.py           ←   全链路传输载体（黑板模式状态容器）
    ├── wiki_governance.py             ←   Wiki 治理枚举（生命周期 + 抽象粒度）
    └── artifacts/                     ←   确定性 ID 生成与校验
```

## 5. 核心数据模型

```
PipelineEnvelope（全链路唯一状态容器）
 ├── trace_id / iteration / max_iterations       ← 闭环追踪与防死循环
 ├── problem_resolution: ResolveProblem          ← 【运用】问题求解状态
 │    ├── problem / agent_id                     ← 初始问题
 │    ├── resolutions: List[str]                 ← 【存储.retrieve】填充的命中知识 ID
 │    ├── outcome: ResolutionOutcome             ← PENDING / SUCCESS / PARTIAL / FAILURE
 │    ├── resultant_situation: str               ← 最终答案（SUCCESS 时）
 │    └── remaining_gap: str                     ← 知识缺口（PARTIAL/FAILURE 时驱动采集）
 ├── source_locators: List[SourceURI]            ← 【采集】目标数据源
 ├── raw_infos: List[Information]                ← 【采集】产出 → L1 原始切片
 ├── labels: List[Labeling]                      ← 【组织】产出 → L2 概念节点
 ├── relations: List[RelatingConcepts]           ← 【组织】产出 → L3 语义边
 ├── complexes: List[Ontology]                   ← 【组织】产出 → L4 知识闭环体
 └── storage_receipts: List[StorageReceipt]      ← 【存储】多后端落盘回执（跨轮次累加）
```

### 四层抽象粒度

| 层级 | 模型 | 说明 | ID 前缀 |
|------|------|------|---------|
| L1 | `Information` | 最细粒度不可变原始符号切片 | `info_` |
| L2 | `Labeling` | 概念节点，对切片的特征分类与语义判断 | `lbl_` |
| L3 | `RelatingConcepts` | 有向语义边，连接离散节点形成可推理网络 | `rel_` |
| L4 | `Ontology` | 知识闭环体，聚拢节点与边的高内聚本体 | `ont_` |

### SourceURI 协议矩阵

| 协议 | 场景 | 示例 |
|------|------|------|
| `repo` | 代码仓库 | `repo:https://git.com#rev:src/main.py#L42-L68` |
| `file` | 本地文件 | `file:///path/to/doc.md#sec:overview` |
| `http` / `https` | 网页/Wiki | `https://wiki.internal.com#anchor` |
| `s3` | 对象存储 | `s3://bucket/key.pdf#page=12` |
| `db` | 数据库 | `db://mysql-prod/cmdb.services#id=1024` |
| `chat` | 对话流 | `chat://agent/sess_id#turn:3-5` |

## 6. 异常处理双轨策略

| 异常类型 | 处理方式 | 典型异常 |
|----------|---------|----------|
| **底层模型/网络异常** | 直接向上透传，交由外层全局恢复节点 | `RateLimitError`, `APITimeoutError`, `ModelServiceUnavailableError` |
| **业务阻断异常** | 抛出 `KnowledgePipelineError`（继承 `AgentBusinessError`），含 `stage` + `user_friendly_hint` | 路径越界、缺失上下文、全源采集失败 |

## 7. 降级保护机制

| 机制 | 说明 |
|------|------|
| **P1-1 背压规模门控** | 独立概念节点数超 `max_labels_for_relation` 时，按跨切片频次采样 Top-K 进入关系建模 |
| **P1-2 部分持久化保护** | 组织环节超时或异常时，已采集的 `raw_infos` 仍会落盘，避免知识丢失 |
| **P2-2 语义降级兜底** | 达到最大迭代上限时，利用已落盘产物执行轻量检索与摘要组装，产出 `outcome=PARTIAL` |

## 8. 快速上手

### 8.1 默认装配

```python
from components.internal_knowledge import (
    create_default_knowledge_engine,
    PipelineEnvelope,
    ResolveProblem,
)

engine = create_default_knowledge_engine(
    llm_client=my_llm_client,          # 必须支持异步非阻塞并发
    vault_root="./data/llm_wiki",      # 存储根目录
    workspace_root=".",                # 工作区根目录
)

envelope = PipelineEnvelope(
    trace_id="trace_001",
    problem_resolution=ResolveProblem(
        problem_id="p_001",
        problem="如何实现依赖倒置？",
    ),
)

result = await engine.execute(envelope)
```

### 8.2 只读快路径

```python
result = await engine.fast_retrieve(envelope)
```

### 8.3 自定义组件注入

```python
from components.internal_knowledge.storage.local_markdown_storage import LocalMarkdownStorage

custom_storage = LocalMarkdownStorage(vault_root="/custom/vault")
engine = create_default_knowledge_engine(
    llm_client=my_llm_client,
    storage=custom_storage,            # 覆盖默认存储
    quality_threshold=0.7,             # 提高质量门槛
    max_concurrency=10,                # 提高并发度
)
```

### 8.4 对外导出符号

| 符号 | 来源 | 用途 |
|------|------|------|
| `create_default_knowledge_engine` | `factory.py` | 总控引擎装配工厂 |
| `InternalKnowledgeEngineProtocol` | `protocols.py` | 聚合协议（`execute` / `fast_retrieve`） |
| `PipelineEnvelope` | `schemas/` | 全链路唯一传输载体 |
| `ResolveProblem` | `schemas/` | 问题求解契约 |
| `ResolutionOutcome` | `schemas/` | 求解结果枚举 |
| `SourceURI` | `schemas/` | 强类型数据源定位符 |
| `SourceScheme` | `schemas/` | 采集源协议枚举 |

## 9. 存储治理规范

物理矩阵：`<vault_root>/<stage>/<layer>/<artifact_id>.md`

| 生命周期 | 目录 | 语义 | 检索权重 |
|----------|------|------|----------|
| **debug** | `debug/` | AI 缓冲区（自动化产物默认仅写此处） | 0.4 |
| **release** | `release/` | 人工审核/准生产 | 0.8 |
| **gold** | `gold/` | 求解闭环已验证的黄金知识 | 1.0 |

治理原则：
- 自动化产物仅写 `debug/`；命中 `release/` 或 `gold/` 自动写入 `.patch_queue.jsonl`
- 跨层引用仅用逻辑 ID（如 `ont_xxx`）防断链
- 检索按 `gold > release > debug` 加权召回
- 支持 `promote_artifact()` 安全迁移（debug → release → gold）

## 10. 扩展指南

| 扩展点 | 操作 | 影响 |
|--------|------|------|
| 新增采集源类型 | 在 `acquisition/handlers/` 新建 handler + `@AcquisitionPluginRegistry.register` | 自动发现，零胶水 |
| 新增存储后端 | 实现 `KnowledgeStorageProtocol`，注入 `create_default_knowledge_engine(storage=...)` | 完全可替换 |
| 新增组织算子 | 在 `organization/plugins/` 实现 `LabelExtractorProtocol` 等子协议 | 通过注册中心挂载 |
| 新增数据源协议 | 在 `SourceScheme` 枚举新增 + 注册对应 handler | 采集路由自动扩展 |

## 11. 并发安全约束

通过 `create_default_knowledge_engine(llm_client=...)` 传入的 LLM 客户端**必须支持异步非阻塞并发调用**。引擎内部使用 `asyncio.Semaphore` 控制并发度（默认 `max_concurrency=5`），并支持阶段级超时配置。
