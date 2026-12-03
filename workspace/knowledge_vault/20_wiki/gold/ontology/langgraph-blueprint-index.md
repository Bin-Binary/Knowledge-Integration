---
type: system-architecture
view: contract
title: Langgraph Knowledge Base Blueprint Index
updated: 2024-05-20
sources:
  - path: graphs/master_graph.py:build_master_agent_graph()
  - path: components/internal_knowledge/protocols.py:InternalKnowledgeEngineProtocol
  - path: config/system_config.py:AgentSystemConfig
tags:
  - blueprint
  - index
  - five-view-model
aliases:
  - Langgraph 知识库蓝图索引
---

# Langgraph Knowledge Base Blueprint Index

本页面是 Langgraph 项目 Obsidian 代码知识库的**页面生成蓝图总表**，指导后续 ingest / deep-analysis 技能按五视图模型逐页生成标准笔记。所有条目必须锚定 [[langgraph-system-spec]] 中的对应实体。

## 页面生成优先级矩阵

| 优先级 | 页型 | 视图 | 目标文件名 | 核心 sources | 依赖前置页 |
|--------|------|------|-----------|-------------|-----------|
| P0 | flow | logical | `master-graph-flow.md` | `graphs/master_graph.py:build_master_agent_graph()` | [[langgraph-system-spec]] |
| P0 | data-entity | runtime | `master-agent-state.md` | `graphs/state.py:MasterAgentState` | [[langgraph-system-spec]] |
| P1 | component | implementation | `internal-knowledge-engine.md` | `components/internal_knowledge/protocols.py:InternalKnowledgeEngineProtocol` | [[langgraph-system-spec]] |
| P1 | deployment-unit | runtime | `agent-application.md` | `app/application.py:AgentApplication`, `api/server.py:create_app()` | [[langgraph-system-spec]] |
| P2 | component | implementation | `agent-runtime-protocol.md` | `api/server.py:AgentRuntimeProtocol` | [[agent-application]] |
| P2 | flow | logical | `recovery-loop-flow.md` | `graphs/recovery_graph.py:create_recovery_node()`, `graphs/guards.py:wrap_recovery_node()` | [[master-graph-flow]] |
| P3 | component | implementation | `intent-recognition-component.md` | `components/intent/hybrid_recognizer.py` | [[master-graph-flow]] |
| P3 | data-entity | runtime | `pipeline-envelope.md` | `components/internal_knowledge/schemas/pipeline_envelope.py` | [[internal-knowledge-engine]] |

## Frontmatter Schema 速查（Tier 1 强制字段）

```yaml
type: <system-architecture|component|flow|data-entity|deployment-unit>
view: <use-case|logical|implementation|runtime|contract>
title: <string>
updated: <YYYY-MM-DD>        # 写入当天
sources:                       # 不带行号
  - path: <relative/path/to/file.py:FunctionOrClassName>
tags: <list[string]>
```

## 双向链接契约速查

| 关系类型 | 语义 | 必须双向 | 示例 |
|----------|------|---------|------|
| `producer-of` | A 产出 B 的数据/状态 | ✅ | [[langgraph-system-spec]] ↔ [[master-agent-state]] |
| `depends-on` | A 运行时依赖 B | ✅ | [[master-graph-flow]] ↔ [[langgraph-system-spec]] |
| `implements` | A 实现 B 的协议 | ✅ | [[agent-application]] ↔ [[agent-runtime-protocol]] |
| `governs` | A 约束 B 的行为边界 | ✅ | [[langgraph-system-spec]] ↔ [[internal-knowledge-engine]] |

## 目录布局规划

```
20_wiki/gold/
├── ontology/                    # 本体层：系统级架构与核心协议
│   ├── langgraph-system-spec.md       ✅ 已生成
│   └── langgraph-blueprint-index.md   ✅ 本页
├── relating/                    # 关系层：流程图与交互序列
│   ├── master-graph-flow.md           ✅ 已生成
│   └── recovery-loop-flow.md          ✅ 已生成
├── labeling/                    # 标签层：组件与模块
│   ├── internal-knowledge-engine.md   ✅ 已生成
│   ├── agent-runtime-protocol.md      ✅ 已生成
│   └── intent-recognition-component.md ✅ 已生成
└── information/                 # 信息层：数据结构与配置实体
    ├── master-agent-state.md          ✅ 已生成
    ├── pipeline-envelope.md           ✅ 已生成
    └── agent-application.md           ✅ 已生成
```

> [!tip] 增量执行指南
> 后续技能调用时，按优先级矩阵从上到下逐页生成。每生成一页，立即更新本索引的状态标记（🔲→✅），并追加 `knowledge_vault/log.md`。
