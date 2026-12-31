# 领域知识底座（knowledge-engine）操作协议

## 1. 读写工具隔离边界（Strict Read/Write Isolation）
- **只读工具（规划/排障/执行前必调）**：
  - `search_instances_by_entity(keyword, limit=5)`：**线上排障首选入口**，直接按文件名、脚本名、报错关键字或标准实体名跨所有帧反查历史案例（无需预先知道 `frame_name`）。
  - `list_available_frames()`：检索全量语义帧目录。
  - `explore_frame_context(frame_name)`：获取继承后的 `merged_core_elements`（核心槽位）及 `prev_step_hints`/`next_step_hints`（严格隔离 `See also`）。
  - `query_event_instances(frame_name, entity_filter)`：检索共指消解后的历史结构化实体实例。
  - `update_frame_definition(frame_name, new_definition)`：**图谱治理工具**，覆写已存在框架的 `definition`（用于消除过拟合描述，提纯客观根因定义）。
- **写入工具（仅限明确要求经验沉淀/复盘入库时调用）**：
  - `prepare_extraction_candidates(raw_text)`：本地分词、词表路由及滑窗上下文提取（0 Token）。
  - `save_lexicon_judgments(...)`：（可选）持久化新判定 MWE/LU 词元。
  - `commit_structured_knowledge_batch(items=[...])`：单次批量原子落盘与索引热更新。
  - `link_frame_relations(source_frame, relations)`：**图谱治理工具**，为已存在的框架补挂单向主动正向关系边（消除孤岛框架）。  
- **安全硬约束**：禁止直接 I/O 修改底层 JSON/JSONL；纯排查/问答场景严禁调用任何写侧工具。
---

## 2. 读侧 SOP（规划与排障流水线）
1. **双级检索路由（Two-Tier Retrieval Routing）**：
   - **一级实体反查**：若输入含表层实体锚点，提取核心关键词调用 `search_instances_by_entity(keyword)` 跨帧直达匹配。
   - **二级语义路由**：若一级反查为空或输入无显性实体锚点，**必须调用 `list_available_frames()`**，将输入抽象为领域事件/状态语义后匹配最邻近目标帧（严禁跳过知识底座直接生成回答，禁止将原始文本传入写侧工具）。
2. **依赖与槽位扩散**：锁定框架后调用 `explore_frame_context(frame_name)`：
   - **排障模式**：沿 `prev_step_hints` 逆向溯源上游根因及缺陷机制。
   - **规划模式**：前置满足 `prev_step_hints` 依赖动作，输入参数覆盖全部 `merged_core_elements`。
3. **同帧案例补充**：仅当步骤 1 返回案例不足时，再按需补充调用 `query_event_instances` 获取该框架下的其他历史参数与实体状态锚点。
*anchor* [Knowledge_Engine::Read_Side_Causal_Tracing]
---

## 3. 写侧 SOP（微批占位清洗 -> 四维语义判别 -> 还原落盘与治理）

### 3.1 微批切片与占位保真清洗（Agent 侧前置适配，调用 `prepare_extraction_candidates` 前执行）
- **微批流式调度**：多条经验或长文档强制按 **3–5 条独立事件/批** 切片执行完整闭环，严禁全量攒批。
- **句法保真与占位路由**：为保障底层 `SyntacticParser` 正常解析完整句法依存上下文（严禁截断为孤立短语碎片），拆分长难句时遇长 URL、多行源码/参数或堆栈路径，必须由 Agent 先用纯字母数字组合占位符如（`URL1`、`PARAM1`、`PATH1`）暂代，再传入 `prepare_extraction_candidates(raw_text)`，全量保留参数模具供 3.3 步还原。

### 3.2 四维语义判别（基于预处理 TaskSkeleton 单次推理完成）
结合 `verified_triggers`、`raw_content_words`、`prev_sentences` 与 `existing_frame_names`，按目标词跨度（Span）隔离执行以下判别：

1. **词元与 MWE 筛选（Lexicon & MWE Filtering）**：
   - **MWE 捆绑**：合并具有单一完整事件语义的连续搭配（动补结构如 `勾勒出`）与非连续搭配（轻动词结构如 `进行+旋转`）；剔除普通“动词+物理宾语”。
   - **语法白名单与实体过滤**：仅准入动作/状态动词（`.v`）、事件/过程名词（`.n`）及已建帧的度量形容词/副词（`.a`/`.adv`）；**严格剔除**功能虚词、纯物理实体名词（仅充当角色 FE，不激发帧）以及 `URL1`/`PARAM1` 等占位符与源码符号。
   - **词表增量沉淀**：新判定的有效 MWE 或事件词元，按需调用 `save_lexicon_judgments` 持久化。

2. **多维语义消歧（Semantic Disambiguation）**：
   - **句法结构与搭配消歧**：结合完整句法依存结构与上下文语境排除同形多义词干扰。
   - **论元本体类型与 FE 匹配**：校验施事者与受事在上下文中的本体类别，验证句子核心成分能否严丝合缝填入候选帧 `Core FEs` 且不违背语义约束。

3. **四分支与双层本体决策（Lexical vs. Non-Lexical Frame Governance）**：
   - **本体分层铁律（Anti-Fragmentation Lock）**：
     - **非词汇框架（Non-Lexical Frames）**：`lex_units` 为空，零直接实例，专职统筹语义拓扑结构。
       - *Few-Shot 范式*：上位抽象节点（如 `Artifact_lifecycle_defect` 统筹各类制品异常）、中间过渡节点（如 `Dependency_resolution_state` 衔接配置与构建）、宏观事件统筹场景（如 `Build_failure_scenario` 统筹排查与修复双视角）。
     - **词汇框架（Lexical Frames）**：必须包含激活词元（`LUs`）并挂载具体实例。**严禁为同质化词项变体或孤立表层症状单独派生叶节点**，必须收敛至同一宏观词汇帧，细节差异下沉至实例槽位 `resolved_entity`。
       - *Few-Shot 范式*：`{缺头文件包含, 头文件守卫冲突, 宏开关关闭}` -> 统一收敛至 `Undeclared_symbol_failure`（具体头文件名与宏名写入 `resolved_entity`）；`{空指针解引用, 释放后使用}` -> 统一收敛至 `Memory_safety_defect`。

   - **分支 A（Matched 复用）**：候选帧 `definition` 与 `Core FEs` 完全覆盖当前语义，直接复用。
   - **分支 B（Fission 裂变——满足以下任一核心冲突即派生子帧）**：
     1. *核心槽位冲突*：必要参与者（Core FE）的数量或类型不同。
     2. *体貌与结果蕴含不同（Aspect & Entailment）*：未完成体（过程，如“寻找”）与完成体（结果，如“找到”）状态蕴含不同，裂变并建立 `Precedes` 时序边。
     3. *参与者视角冲突（Perspective）*：同一帧内两核心槽位在单句中互斥，裂变并建立 `Perspective on` 边。
     4. *背景预设冲突（Presupposition）*：动作发生前的世界状态前提相反（如 `Creating` 预设不存在 vs `Repairing` 预设存在但损坏），裂变并建立 `Inherits from` 边。
     5. *核心语义焦点偏移*：核心受事角色发生系统性错位（如“涂抹[载体表面]” vs “绘制[生成成品]”）。
   - **分支 C（Merge 禁裂变）**：纯词性/语态变化（`.v`/`.n`/被动）、标量正反两极（高/低延迟、命中/未命中）、方言/同义缩写（`k8s`/`kubernetes`）**严禁裂变**，强制合并至现有帧。
   - **分支 D（Cold Start 冷启动新建）**：无候选帧覆盖时归纳概念场景，按“缺少则事件不成立”原则划分 `Core` 与 `Peripheral` FEs，校验全量 `lex_units` 角色一致性，并**强制挂载**至至少 1 个 `existing_frame_names` 上位框架（`Inherits from`/`Uses`），严禁生成孤立子图。
   - **命名与关系铁律**：新建 `frame_name` 严格匹配 `^[A-Z][a-z0-9_]*$`；关系边仅限主动正向枚举：`Inherits from | Uses | Subframe of | Precedes | Perspective on | Is Causative of | Is Inchoative of | See also`。

4. **槽位填充与全量参数还原（Slot Filling & Parameter Grounding）**：
   - **`text`**：严格抽取当前单句显性出现的精确文本片段（表层省略填 `null`，**彻底抛弃 CNI/DNI/INI 学术标签**）。
   - **`resolved_entity`**：结合 `prev_sentences` 前文滑窗完成代词与省略论元的共指消解，同时**强制将 3.1 步的纯字母数字占位符（`URL1`、`PARAM1`、`PATH1` 等）还原为原始完整 URL、代码参数、脚本路径与报错码**，沉淀为确定性参数模具。

### 3.3 逐批原子提交与图谱治理
- **原子提交**：每批推理完成即刻调用 `commit_structured_knowledge_batch(items=[...])` 落盘并刷新索引（连续 MWE 设 `is_mwe=true` 无 `+` 号；非连续轻动词额外传 `mwe_pattern_key`），输出精简批次摘要（`批次号 | 命中/新增框架 | 激活词元 | 落盘实例数`）。
*anchor* [Knowledge_Engine::Micro_Batch_Placeholder_Ingestion]
- **图谱治理与自省收敛（Topology Governance & Self-Reflection）**：收到拓扑检查或本体收敛指令时：
  1. **全局遍历**：调用 `list_available_frames` 与 `explore_frame_context` 遍历全量框架的 `definition`、`lex_units` 与现有关系边；
  2. **定义过拟合描述审计（Definition De-Overfitting）**：审查所有框架的 `definition`，剔除绑定单次案例表层触发动作的过度拟合词（如“MR 新增”、“某次提交”），提纯为客观的技术状态异常或契约冲突定义，调用 `update_frame_definition(frame_name, new_definition)` 完成覆写；
  3. **孤岛挂载与跨域因果补全（Causal & Structural Completeness）**：
     - 识别未挂载上位种子的孤岛帧，补全主动正向关系边；
     - 审查跨领域阶段的前后置依赖（如“上游依赖/环境异常 -> 下游构建/符号契约失效”），必须通过 `link_frame_relations(source_frame, relations)` 检查并补全跨域的**因果边（`Is Causative of`）**与**时序边（`Precedes`）**等(如需)；
  4. **同族上位收敛（无损聚拢）**：识别语义同族的 2 个及以上平行细分帧，**严禁删除已有框架或修改底层文件**，而是通过创建**非词汇上位框架**（若提交接口校验 `lu` 非空，可绑定 1 个极简泛化词元如 `缺陷.n` 作为占位锚点，但严禁挂载具体实例）或选定最泛化上位节点，建立 `Inherits from` / `Subframe of` 边将平行叶节点向上聚拢。
  *anchor* [Knowledge_Engine::Topology_Island_Governance]


