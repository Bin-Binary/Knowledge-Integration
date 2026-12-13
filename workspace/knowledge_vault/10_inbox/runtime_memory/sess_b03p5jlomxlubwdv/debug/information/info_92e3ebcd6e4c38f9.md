---
info_id: "info_92e3ebcd6e4c38f9"
cognizer_id: "working_memory_agent"
topic: "infra_submodules_groupC_conclusions"
source: "chat://runtime/sess_b03p5jlomxlubwdv#infra_submodules_groupC_conclusions"
trace_id: "tr_150bahkgmxlucsyj"
---

# sess_b03p5jlomxlubwdv (infra_submodules_groupC_conclusions)

## 核心摘要

> [!abstract] 一句话摘要
> [infra_submodules_groupC_conclusions] 来自 `chat://runtime/sess_b03p5jlomxlubwdv#infra_submodules_groupC_conclusions` 的原始符号切片。

## 原始切片明细

<!-- summary: infra submodules 第3组(组C)6个topic的六件套结论与落盘路径 -->
Step5（submodules 第3组 = 组C「扩展装配与可观测性」）结论，{kb-root}=/code-kb（okl.mjs 全域不存在，resolve/scaffold/pipeline status 不可用，按 /skills/okl-authoring/templates/submodule/*.template.md + references/frontmatter-schema.md 手工等价落盘）。

组C 6 个 topic 及源码落点：
1. 工具自发现注册 — sources/infra/tools/{__init__.py,registry.py,git_tools.py,memory_tools.py,think_tools.py}；AggregatedToolRegistry.build_from_catalog()、get_tools_for_agent(agent_name)、@register_provider、inspect.signature 依赖注入、provider 优先级 GitToolProvider=20 / McpToolProvider=30、保留名过滤。
2. 技能目录加载与桥接 — sources/infra/skills/{catalog_loader.py,skill_loader.py}；SkillCatalog 解析 integration.json + */SKILL.md frontmatter、global-agents 权限、DeepAgentSkillLoader 映射虚拟根 /skills、create_deep_agent(skills=...)、渐进式披露。
3. MCP连接池 — sources/infra/mcp/{client_manager.py,tool_provider.py}；McpClientManager 连接复用、stdio/sse/streamable_http 降级、McpToolProvider 注册进 Catalog 前做权限过滤。
4. 统一异常与声明式映射 — sources/infra/{exceptions.py,registry_exception_mapper.py,default_exception_specs.py}；RegistryExceptionMapper.map → FailureContext → DeepAgentExecutionError，GraphInterrupt 严格透传，异常规格声明化（default_exception_specs）。
5. 可观测性基础设施 — sources/infra/observability/{__init__.py,core.py,legacy_context.py,metrics/,sinks/} + sources/infra/event_bus/{bus.py,schemas.py}；contextvars 传递 trace_id/session_id、脱敏、log_execution、emit_component_status；事件总线解耦 metrics/sinks。
6. 向量存储与质量评估 — sources/infra/vector/{local_embedder.py,qdrant_store.py} + sources/infra/quality_evaluator.py；LocalSentenceEmbedder(BAAI/bge-small-zh-v1.5)、QdrantVectorStore(COSINE)、TwoStageQualityEvaluator L1 零Token快筛 / L2 语义深评。

六件套实际模板只有 4 件（overview / api-both / feature-coupling / state-transition），本步每 topic 落 4 件共 24 页，路径 /code-kb/repos/infra/submodules/{topic}/。confidence 一律 medium（符号名来自 Step#1 定向确认，中间件/异常规格细节未逐行核对）。

## 遗留问题
- 待 3.2 阶段提炼概念节点与跨切片关联

---
**归属架构**：[[Unclassified_Architecture]]
