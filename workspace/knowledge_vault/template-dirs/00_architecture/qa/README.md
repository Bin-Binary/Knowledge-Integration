# qa（架构与设计决策问答库）
* **定位**：按架构粒度拆分的长效问答档案，用于承载持续增长的模块设计与工程实践 QA。
* **规范**：单条问答统一使用 `### Q<编号>：<标题>` 标题层级，确保 Markdown 切片器精准按标题分块。
* **目录**：[[QA_01_Architecture_And_DIP]] | [[QA_02_Registry_And_Routing]] | [[QA_03_Patterns_And_Contracts]] | [[QA_04_Micro_Tricks_And_Storage]]

## 提示词：

提炼对话中可以收敛到以下粒度的问题，并分段输出为可直接复制的markdown原格式(不要网页渲染)QA对。

### 一、粒度收敛标准（四选一，严禁自创分类）
- `[[QA_01_Architecture_And_DIP]]`（粗粒度）：方法论、架构原则（DIP/六边形/ACL）、系统边界、模块依赖方向、全链路生命周期。
- `[[QA_02_Registry_And_Routing]]`（中观粒度）：插件注册机制、路由与分发策略、多策略组合（Chain/Composite）、状态流转控制。
- `[[QA_03_Patterns_And_Contracts]]`（细粒度）：标准抽象基类、设计模式（模板方法/策略/适配器）、数据契约边界（贫血/充血模型）、接口签名与职责切分。
- `[[QA_04_Micro_Tricks_And_Storage]]`（精细粒度）：微观代码技巧、特定算法（如哈希/并查集）、序列化/存储格式（Markdown/Pydantic 校验）、防呆与边界防御细节。

### 二、元规则：语义压缩标记提取
为了让人类与 AI 对齐同一套高维“解码表”，每条 QA 必须沉淀出高信息密度的**压缩词（Semantic Compression Tokens）**：

1. **约束条件**：零模糊修饰语（不使用“优雅地”、“安全地”等副词/形容词）。
2. **基础性**：严格锚定于领域标准的原语、设计模式或正式分类学术语。
3. **输出**：在响应末尾附加1至3个可复用的**命令锚点**（`[领域：：原语/模式]`），作为未来零样本回忆的确定性触发器。

### 三、QA 输出格式规范
1. 必须使用三级标题 `### Q<X>：<问题核心标题>` 开头（若未知当前最大编号，暂用 `Q_NEW` 占位）；
2. 每个 QA 对必须包裹在独立的 ````markdown` 代码块中，确保可直接分段复制原格式；
3. 以下为标准输出示例（**严禁将示例作为答案输出**）：

```markdown
### Q_NEW：在 Pydantic 动态拆解（create_model）与底层流式聚合过程中，如何避免消息列表原地污染及参数透传导致的网关校验报错？
* **归属档案**：[[QA_04_Micro_Tricks_And_Storage]]（精细粒度）
* **核心疑惑**：降级并发请求多个分片时，若直接修改 ctx.messages 或原样透传 response_format、include_raw 等参数给 primary_model.astream，会导致各并发分片提示词互相污染或触发网关层二次校验拦截。
* **核心释义**：不可变载荷克隆与参数白名单清洗（Immutable Payload Cloning & Kwargs Sanitization）是指在并发子任务构造前深拷贝消息序列，并显式剔除服务端严格校验参数后再发起流式调用的防御性编码技巧。
* **核心答案**：在异步并发分片（asyncio.gather）场景下，所有批次共享同一个 ctx.messages 引用，必须在追加分片指令前执行深拷贝并兼容 LangChain BaseMessage、dict 与 PromptValue 三种载体；同时在降级走 astream 文本流式拉取时，必须过滤掉 response_format、method 和 include_raw 参数，防止内网网关在流式模式下依然启用服务端严格 JSON Schema 校验而提前拦截。
* **真实正反例对比**：
  * ❌ **反例（Anti-Pattern）**：在 _generate_chunk_items 中直接对 ctx.messages[-1]["content"] += instruction 进行原地修改，且直接将 **ctx.kwargs 透传给 ctx.primary_model.astream(final_msgs, **ctx.kwargs)。（死穴：并发协程间提示词相互串扰导致后一批次看到前一批次的指令，且 response_format 透传给 astream 会导致网关直接拒绝或触发不支持的参数报错）。
  * ✅ **正例（Best Practice）**：通过 append_instruction_to_messages 对 messages 进行深拷贝并使用 model_copy(update=...) 安全追加指令；在 _stream_and_parse 中通过集合排除 ("response_format", "method", "include_raw") 构造 safe_kwargs 后再调用 astream，最后交由 try_heal_structured_output 完成本地剥离与反序列化。（核心收益：并发批次间完全隔离无副作用，彻底绕过网关层服务端校验阻断）。
* **压缩词**：
  * 问题描述：`并发共享状态污染 (Shared-State Race)` 、 `透传参数越界校验 (Passthrough Schema Rejection)`
  * 核心答案：`不可变防御性深拷贝 (Defensive Deep Copy)` 、 `关键字参数白名单清洗 (Kwargs Sanitization)` 、 `流式降级本地容错解析 (Streaming Fallback Healing)`
```

