# 领域知识底座（knowledge-engine）操作协议

## 1. 读写工具隔离边界（Strict Read/Write Isolation）
- **只读工具（规划/排障/执行前必调）**：
  - `search_instances_by_entity(keyword, limit=5)`：**线上排障首选入口**，直接按文件名、脚本名、报错关键字或标准实体名跨所有帧反查历史案例（无需预先知道 `frame_name`）。
  - `list_available_frames()`：检索全量语义帧目录。
  - `explore_frame_context(frame_name)`：获取继承后的 `merged_core_elements`（核心槽位）及 `prev_step_hints`/`next_step_hints`（严格隔离 `See also`）。
  - `query_event_instances(frame_name, entity_filter)`：检索共指消解后的历史结构化实体实例。
- **写入工具（仅限明确要求经验沉淀/复盘入库时调用）**：
  - `prepare_extraction_candidates(raw_text)`：本地分词、词表路由及滑窗上下文提取（0 Token）。
  - `save_lexicon_judgments(...)`：（可选）持久化新判定 MWE/LU 词元。
  - `commit_structured_knowledge_batch(items=[...])`：单次批量原子落盘与索引热更新。
  - `link_frame_relations(source_frame, relations)`：**图谱治理工具**，为已存在的框架补挂单向主动正向关系边（消除孤岛框架）。  
- **安全硬约束**：禁止直接 I/O 修改底层 JSON/JSONL；纯排查/问答场景严禁调用任何写侧工具。

## 2. 读侧 SOP（规划与排障流水线）
1. **快捷实体反查（排障优先）**：若输入包含具体文件名、脚本路径或报错关键词，提取 1~2 个核心锚点词（如脚本名、产物名、报错码）调用 `search_instances_by_entity(keyword)`跨帧反查，直接定位命中的 `frame_name` 与历史根因实体；若为抽象任务规划，调用 `list_available_frames()` 匹配目标帧（禁止将原始日志传入写侧工具）。
2. **依赖与槽位扩散**：锁定框架后调用 `explore_frame_context(frame_name)`：
   - **排障模式**：沿 `prev_step_hints` 逆向溯源上游根因及缺陷机制。
   - **规划模式**：前置满足 `prev_step_hints` 依赖动作，输入参数覆盖全部 `merged_core_elements`。
3. **同帧案例补充**：仅当步骤 1 返回案例不足时，再按需补充调用 `query_event_instances` 获取该框架下的其他历史参数与实体状态锚点。

## 3. 写侧 SOP（预处理 → 推理判别 → 原子落盘）
1. **前置清洗与路由**：将长难句拆分为短陈述句，剔除堆栈时间戳与深层括号（长路径暂用代称，落盘前还原），调用 `prepare_extraction_candidates(raw_text)`。
2. **四维语义判别（单次推理完成）**：
   - **词元筛选（MWE/LU）**：合并轻动词结构（`进行+旋转`）与动补搭配（`勾勒出`），剔除“动词+物理宾语”；仅保留动作动词（`.v`）、过程名词（`.n`）、度量形容词（`.a`），严禁收入纯物理实体名词或虚词。
   - **四分支框架决策**：
     1. *Matched（复用）*：`definition` 与 `Core FEs` 完全覆盖则直接复用。
     2. *Fission（裂变）*：仅当角色类型/数量、体貌阶段结果（建 `Precedes` 边）或视角/前置条件（建 `Perspective on`/`Inherits from` 边）存在实质冲突时派生子帧。
     3. *Merge（禁裂变）*：词性/语态变化、标量两极、同义缩写强制合并至现有帧。
     4. *Cold Start（冷启动）*：无候选帧时新建，**必须**挂载至至少 1 个 `existing_frame_names` 上位框架（`Inherits from`/`Uses`），严禁生成孤立子图。
   - **命名正则**：新建 `frame_name` 严格匹配 `^[A-Z][a-z0-9_]*$`。
   - **关系边枚举**：仅限 `Inherits from | Uses | Subframe of | Precedes | Perspective on | Is Causative of | Is Inchoative of | See also`。
   - **槽位与共指消解（Role & Coreference）**：`text` 填当前句显性片段（省略填 `null`）；`resolved_entity` 结合 `prev_sentences` 还原代词/省略主宾语为完整标准实体名（保留路径/报错码/文件名）。
3. **原子提交**：打包全量事件调用 `commit_structured_knowledge_batch(items=[...])`（连续 MWE 设 `is_mwe=true` 无 `+` 号；非连续轻动词额外传 `mwe_pattern_key`），落盘后仅汇报命中/新增的 `frame_name`、激活词元及核心槽位实体。
4. **图谱治理（补全孤岛关系）**：若收到拓扑检查或关系补全指令，先通过 `list_available_frames` 与 `explore_frame_context` 识别未挂载上位种子的孤岛帧，再调用 `link_frame_relations(source_frame, relations)` 补全主动正向关系边（严禁传反向标签）。


[Knowledge_Engine::Read_Write_SOP]
[FrameNet::Semantic_Fission_And_Grounding]
[NLP::Coreference_And_Slot_Extraction]
