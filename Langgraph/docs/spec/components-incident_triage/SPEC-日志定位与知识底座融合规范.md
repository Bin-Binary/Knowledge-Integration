SPEC：日志根因定位（incident_triage）与框架知识底座融合规范

归档路径：docs/spec/SPEC-日志定位与知识底座融合规范.md
主责组件：components/incident_triage（领域分类与因果剪枝）、components/internal_knowledge（统一存储与自演进底座）
状态：对齐定稿（Aligned v1.0）
核心目标：贯彻“单一事实源（SSOT）+ 算子领域隔离”原则，物理删除 incident_triage 中与知识底座重复的存储、加载与提案落盘代码（约 45% 冗余），仅保留其独有的日志滑窗、指纹匹配与因果下游剪枝算法，全面复用 FrameVaultStorage 的全生命周期治理能力。

1. 领域同构映射与职责边界（复用什么 vs 保留什么）

从认知语义上看，日志根因定位本质上是**“激活词（指纹正则/共现词）唤醒框架（故障类型） ➔ 沿因果关系剪枝锁定根因 ➔ 填充核心槽位（Core FEs）”的过程。两者底层数据模型完全同构，但检索与收敛方向相反，因此采取“存储与演进完全合并 + 分类与剪枝插件保留”**的架构：

维度	通用对话/代码检索（internal_knowledge 默认算子）	日志根因定位（incident_triage 专用流水线）	融合裁决
物理存储与注册表
	frames/<FrameName>.json + information/ + frame_index.json	原本独立维护 10_inbox/ 与 20_wiki/ 分区 YAML	100% 合并：故障框架直接存入统一 frame_vault（可加前缀或领域标识区分），废除私有目录。
字段语义映射
	frame_name / frame_elements / lex_units / relations / status	problem_type / core_fields / patterns / Causative 边 / evolution_meta	1:1 无损映射：正则指纹即 lex_units，因果边即 Is Causative of / Precedes，草稿隔离即 status="draft"。
输入预处理
	驼峰/蛇形拆分 + 英文词形还原 + 中文 Bigram	数千行构建日志需先走 slice_error_windows 锚点滑窗 + 噪声行过滤	保留专用：window_slicer.py 保留，防止长日志 token 爆炸与词形误还原。
多框架收敛裁决
	高分胜出 + 吞并父框（保留高分具体框架，扩散带出父框约束）	因果溯源剪枝（上游 OOM 弱词分低，下游链接报错分高；必须剔除下游症状，只留上游根因）	保留专用：DeterministicRuleStrategy 的 DAG 下游剪枝与弱词共现滑窗完整保留。
未命中 LLM 兜底与演进
	FrameExtractor 拟议新框架或扩充词元，以 status="draft" 落盘	LLMClusteringStrategy 拟议新指纹，通过 InboxWriterBridge 写 10_inbox/debug/	100% 合并：废除 InboxWriterBridge，直接调用知识底座 create_frame(..., status="draft") 或 enrich_frame。

1. 领域同构映射与职责边界（复用什么 vs 保留什么）导出到 Google 表格中

2. 激进代码裁剪清单（删除冗余模块）

在 components/incident_triage/ 下直接物理删除以下与知识底座重复的模块：
1. 直接删除 inbox_writer.py（InboxWriterBridge）：
	• 理由：其 MD5 签名生成、YAML 提案序列化及 10_inbox/debug/ 目录维护逻辑与 FrameVaultStorage 的新建/更新/草稿隔离完全重复。
2. 直接删除 wiki_loader.py（分区 YAML 加载器）：
	• 理由：不再维护 20_wiki/issues_categorize/、relations.yaml 等碎片 YAML，改为直接读取 FrameVaultStorage 的内存只读快照（VaultIndexSnapshot）。
3. 大幅精简 taxonomy.py：
	• 理由：删除 C1 唯一性、C12 DAG 防环等已在 schemas/frame.py 与 FrameUpdater 中实现的重复校验，仅保留 CooccurrenceRoute 和 ConvergenceRule 两个领域专属规则模型。
4. 完整保留（核心领域资产）：
	• window_slicer.py、strategies/deterministic_rule.py、strategies/llm_clustering.py、engine.py、contracts.py、registry.py 及 stages/ 四阶段管道。

3. 统一数据映射契约（ProblemType ↔ FrameDefinition）

故障框架在 FrameVaultStorage 中以标准 FrameDefinition 形态存储（遵循首字母大写命名规范，如 Build_dependency_conflict、Compute_resource_bottleneck）：
json
{
  "frame_name": "Compute_resource_bottleneck",
  "definition": "构建或测试进程因内存耗尽（OOM）或磁盘空间不足被系统强制终止。",
  "is_lexical": true,
  "status": "verified",
  "frame_elements": [
    { "name": "Resource_Type", "definition": "耗尽的资源类型（Memory_OOM / Disk_Space_Full）", "is_core": true },
    { "name": "Victim_Process", "definition": "被终止的目标进程", "is_core": true }
  ],
  "lex_units": ["No space left on device", "Cannot allocate memory"],
  "relations": [
    {
      "relation_type": "Is Causative of",
      "target_frame": "Build_dependency_conflict",
      "note": "内存或磁盘耗尽会导致后续编译链接阶段报缺库或文件截断错误"
    }
  ],
  "source_info_ids": ["info_triage_seed_001"]
}
请谨慎使用此类代码。

4. 两条标准桥接协议实现规范

在 components/incident_triage/bridges/frame_vault_bridge.py（单文件 <= 180 行）中统一实现以下两个协议，直接对接 FrameKnowledgeProtocol（即 InternalKnowledgeEngine）：

4.1 检索与修复建议桥接（KnowledgeBridgeProtocol）

• search_solutions(query: str, limit: int = 3) -> Sequence[KnowledgeSolution]：
	1. 调用知识底座 inspect_frame(problem_type) 获取该故障框架关联的 source_info_ids。
	2. 调用 load_contents(info_ids) 惰性水合对应的历史根因分析卡片与修复方案正文，封装为 KnowledgeSolution 返回给 KnowledgeAdvisorStage。
• save_debug_card(payload: Dict[str, Any]) -> str：
	• 将需人工复核的故障诊断快照封装为 Information 卡片，调用 storage.save_informations() 落盘至 information/ 留存证据。

4.2 自演进闭环桥接（TriageEvolutionBridgeProtocol）

• emit_debug_proposal(payload: Dict[str, Any]) -> str：
	1. 接收 LLMClusteringStrategy 产出的 llm_proposal（包含 proposal_type、problem_type、patterns、core_fields、summary）及错误日志片段 unknown_fragments。
	2. 先将 unknown_fragments 作为原始证据 Information 写入 information/，拿到确定性 info_id。
	3. 分支 A（proposal_type == "append_pattern" 且框架已存在）：调用知识底座 enrich_frame(frame_name, new_lex_units=patterns, new_info_ids=[info_id]) 原地扩充指纹。
	4. 分支 B（proposal_type == "new_problem_type" 或框架不存在）：将 problem_type 规范化为首字母大写驼峰下划线，映射 core_fields 为 Core FEs，调用 create_frame(..., status="draft") 落盘为未审核草稿（日常运行期 include_draft=False 自动隔离，防止未验真正则误触发）。
• delegate_verification(proposal_id: str, problem_context: Dict[str, Any]) -> str：
	• 生成标准验真任务回执；当外部沙盒或人工验真通过后，调用知识底座将对应框架的 status 从 "draft" 升级为 "verified"，正式进入生产分类词典。

5. 实施与验收标准

1. 文件行数与清洁度：新增桥接文件严格 <= 180 行；确认 inbox_writer.py 与 wiki_loader.py 已物理删除，全仓无残留导入。
2. 端到端闭环测试（tests/components/incident_triage/test_triage_frame_bridge.py）：
	• 因果剪枝联动：在 FrameVaultStorage 中存入 Compute_resource_bottleneck（Is Causative of ➔ Build_dependency_conflict），输入级联报错日志，断言 TriageEngine 剪除下游症状锁定上游根因，并通过 KnowledgeAdvisorStage 成功水合关联的修复建议卡片。
	• 未知异常自演进草稿：输入全新未知报错日志触发 LLMClusteringStrategy，断言 EvolutionEmitterStage 自动在 frame_vault/frames/ 生成 status="draft" 的新故障框架及 information/ 证据切片，且默认检索不会被草稿污染。