---
info_id: "info_0dfdfc73ff5e9689"
cognizer_id: "working_memory_agent"
topic: "infra_step3_groupA_submodules_pages"
source: "chat://runtime/sess_b03p5jlomxlubwdv#infra_step3_groupA_submodules_pages"
trace_id: "tr_150bahkgmxlucsyj"
---

# sess_b03p5jlomxlubwdv (infra_step3_groupA_submodules_pages)

## 核心摘要

> [!abstract] 一句话摘要
> [infra_step3_groupA_submodules_pages] 来自 `chat://runtime/sess_b03p5jlomxlubwdv#infra_step3_groupA_submodules_pages` 的原始符号切片。

## 原始切片明细

<!-- summary: Step#3 第1组(组A:模型适配与韧性链)5个topic六件套落盘于 /code-kb/repos/infra/submodules/，共24文件；middlewares 实际路径为 deepagent/middlewares/ -->
【Step#3 第1组落盘结论（组A：模型适配与韧性中间件链）】

## 关键环境事实（本轮新确认）
- okl.mjs 在 /skills 全域不存在（glob **/*.mjs 仅命中 /sources/aI-about/... 无关文件），scaffold / resolve / pipeline status 三条命令均不可用 → 采用「直读 /skills/okl-authoring/templates 与 references 手工等价落盘」替代。
- /skills/okl-authoring/templates/submodule/ 实际只含 4 个模板：api-both / feature-coupling / overview / state-transition；constrains 与 data-models 的 submodule 级模板缺失，对应仓级模板为 templates/api-depend.template.md、templates/data-models.template.md。故 constrains/data-models 按 frontmatter 八字段 + 语义等价 section 落盘。
- /code-kb/repos/infra/ 目前仅 overview.md（architecture.md 仍缺，terrain 闸门 1/2 未闭合）。
- 仓库实际顶层目录（本轮 ls 确认）：README.md、SPEC.md、__init__.py、adapters.py、backends/、deepagent/、deepagent_runtime.py、default_exception_specs.py、event_bus/、exceptions.py、llm/、mcp/、middlewares/、observability/、quality_evaluator.py、registry_exception_mapper.py、sanitization_pipeline.py、skills/、tools/、vector/。
- **重要纠正**：/sources/infra/middlewares/ 下只有 deepagent_bridge.py、deepagent_context_window.py、deepagent_telemetry.py、deepagent_tool_sanitizer.py 四个文件；model_failover / local_json_healer 不在该目录，应在 /sources/infra/deepagent/middlewares/ 下（Step#1 记录路径需修正）。observability 是目录而非单文件。

## 组A 5 个 topic 职责边界一句话
1. 模型适配器（adapters.py + llm/）：把 DeepWorkerSpec 中的模型声明转换为统一 chat/embedding 实例，收敛 provider 差异；无内部拆分，最小职责单元。
2. 模型灾备切换中间件（deepagent/middlewares/）：瞬态 400 类错误先原地重发，耗尽后切备用模型，最终失败上交 RegistryExceptionMapper；GraphInterrupt 严格透传。
3. JSON容错修复中间件（deepagent/middlewares/）：在结构化输出解析边界做语法层容错修复（围栏/尾逗号/引号/括号配平），失败给显式信号，不改语义。
4. 输入清洗与JSON修复管道（sanitization_pipeline.py）：仓库级单一清洗实现源，纯函数有序步骤管线，被执行器与 JSON 修复中间件共同复用。
5. 韧性聊天模型包装（deepagent/spec.py: ResilientChatModel）：在 chat 模型外做装饰，提供有限重试、伪终止续推、接口透传。

## 依赖边（depends-on）
- 模型灾备切换中间件 → {模型适配器, 韧性聊天模型包装}
- JSON容错修复中间件 → 输入清洗与JSON修复管道
- 韧性聊天模型包装 → 模型适配器
- 模型适配器 / 输入清洗与JSON修复管道：无仓内子模块前置依赖，省略 depends-on 字段，依赖关系写在正文双链。

## 落盘清单（24 个文件，均绝对路径）
- /code-kb/repos/infra/submodules/模型适配器/{overview,api-both,feature-coupling,constrains,data-models}.md（5）
- /code-kb/repos/infra/submodules/模型灾备切换中间件/{overview,api-both,feature-coupling,state-transition,constrains,data-models}.md（6，唯一保留 state-transition 的 topic：PRIMARY→RETRYING→FAILED_OVER/ESCALATED→DONE 请求内状态机）
- /code-kb/repos/infra/submodules/JSON容错修复中间件/{overview,api-both,feature-coupling,constrains,data-models}.md（5）
- /code-kb/repos/infra/submodules/输入清洗与JSON修复管道/{overview,api-both,feature-coupling,constrains,data-models}.md（5）
- /code-kb/repos/infra/submodules/韧性聊天模型包装/{overview,api-both,feature-coupling,constrains,data-models}.md（5）

## 低置信度/待核点（须在 deep-dive 或 lint 阶段补）
- 全部函数级签名未逐行核对，api-both 中已标注「签名待核」，confidence 多为 low/medium。
- 灾备中间件重发次数与备用模型切换后的持久策略、伪终止判据、清洗管道「单步失败是否静默跳过」三处标为待核。
- 每个 topic 的 flow 链接指向尚未创建的 /code-kb/repos/infra/flows/*，属前向链接，candidate-flows/usecases stage 需回填。

## 后续（第2/3组 topic 候选，供下游 stage 复用）
组B：运行时配置规范(DeepWorkerSpec) / 子智能体装配与中间件链 / 运行时工厂与执行器 / 受控文件系统后端 / 本地沙箱与权限守卫 / 横切治理中间件。
组C：工具自发现注册 / 技能目录加载与桥接 / MCP连接池 / 统一异常与声明式映射 / 可观测性基础设施 / 向量存储与质量评估。

## 遗留问题
- 待 3.2 阶段提炼概念节点与跨切片关联

---
**归属架构**：[[Unclassified_Architecture]]
