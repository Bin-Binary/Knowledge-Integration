---
info_id: "info_28db27412c1ae6fd"
cognizer_id: "working_memory_agent"
topic: "infra_step10_global_relate_pages"
source: "chat://runtime/sess_b03p5jlomxlubwdv#infra_step10_global_relate_pages"
trace_id: "tr_150bahkgmxlucsyj"
---

# sess_b03p5jlomxlubwdv (infra_step10_global_relate_pages)

## 核心摘要

> [!abstract] 一句话摘要
> [infra_step10_global_relate_pages] 来自 `chat://runtime/sess_b03p5jlomxlubwdv#infra_step10_global_relate_pages` 的原始符号切片。

## 原始切片明细

<!-- summary: global-relate 落盘 5域+5契约+3用例+coverage；okl.mjs 全域缺失致 pipeline done 不可执行 -->
Step#10 global-relate 结论（infra 单仓升维到工作区层）：
1. 业务域 5 个：智能体运行时域（spec→build_worker→run 主干）、模型韧性域（适配/重试/灾备/伪终止续推/JSON修复）、受控执行安全域（BackendFactory+WorkspacePathGuard+编码降级+错误不抛穿）、能力供给域（本地工具自发现/技能目录/MCP 三源一收口 AggregatedToolRegistry）、观测与质量域（contextvars 遥测/事件总线/向量检索/两阶段质量评估）。
2. 跨边界契约 5 条（contract-kind 均落在 registry 枚举内）：
   - DeepWorkerSpec 装配契约 → kind: rpc（进程内 Python 对象契约，17 字段 frozen，唯一配置面；无 YAML/DB/热更新）
   - LLM 网关调用契约 → kind: http（provider HTTP；瞬态 400 两段式：原地重发 1 次→切备用模型；GraphInterrupt 唯一透传例外）
   - MCP 工具调用契约 → kind: rpc（JSON-RPC，stdio/sse/streamable_http 自动降级，langchain_mcp_adapters.MultiServerMCPClient 唯一使用点）
   - 事件总线事件契约 → kind: event（event_bus/bus.py + schemas.py；脱敏先于落盘为硬约束）
   - 结构化输出 JSON 契约 → kind: frame（LLM 结构化输出解析边界；sanitization_pipeline.py 单一实现源 + local_json_healer 只做语法层修复、失败显式信号）
   全部 producer=infra，consumer=业务 agent 仓（未 ingest）→ status: partial，已在 /code-kb/global/architecture/coverage.md 待接合边表登记。
3. 跨仓端到端用例 3 个：DeepAgents智能体端到端执行、模型故障韧性保障端到端、受控工具与Shell执行端到端（编排+链接为主，逐步链回 repos/infra/usecases/* 与 submodules/*）。
4. 工具缺口：okl.mjs 全域物理缺失（glob / 返回 No files found），scaffold domain/contract/use-case 与 pipeline done global-relate 均不可执行，本 stage 用直读 templates/{domain,contract,use-case}.template.md 手工等价落盘，stage done 无工具级校验。
5. 遗留：supplements 仍缺 constraints.md / resource-analysis.md / human-interfaces.md / api-depend.md / data-models.md；submodules 组C 余 5 topic×4 件未落盘（前向链接已预置，建页后自动闭合）。

## 遗留问题
- 待 3.2 阶段提炼概念节点与跨切片关联

---
**归属架构**：[[Unclassified_Architecture]]
