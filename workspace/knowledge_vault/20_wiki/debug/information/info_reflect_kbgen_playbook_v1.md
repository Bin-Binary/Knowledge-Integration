---
info_id: "info_reflect_kbgen_playbook_v1"
cognizer_id: "reflection_agent"
topic: "knowledge_base_generation_playbook"
source: "chat://reflection/e2e_plan_002#playbook"
trace_id: "tr_73d3928aaef7410d"
maturity: "debug"
task_type: "complex_plan"
complexity: "high"
confidence: 0.75
sample_size: 4
---

# 知识库生成任务复盘手册 v1（Langgraph / okl-ingest）

## 核心摘要

> [!abstract] 一句话摘要
> 生成 `sources/Langgraph` 知识库（okl-ingest 十阶段）的四轮实战复盘：okl.mjs 缺失需人工 scaffold、重复读是最大浪费、验收即收卷是收敛关键、断点恢复必须从断点后一步继续。

## 原始切片明细

### 任务画像

| 项 | 值 |
|---|---|
| 指令 | /plan 生成sources\Langgraph的知识库 |
| 契约 | okl-ingest（10 stage）+ okl-authoring（frontmatter/落点/双链） |
| stage 顺序 | terrain → submodules → candidate-flows → repo-usecases → supplements → global-relate → backlinks → coverage → deep-dive → global-synthesis |
| 源仓库 | workspace/sources/Langgraph（237 文件 / 215 .py / 约 24086 行） |
| kb-root | workspace/code-kb |
| 计划规模 | 22~26 个子步骤，写盘执行器 workspace_builder |

### 第一条：先确认 okl.mjs 是否存在，不要全盘搜索

`{using-okl-skill-root}/scripts/okl.mjs` 在本工作区**不存在**，`/skills` 下各 okl 技能目录只有 SKILL.md 与 references，没有 scripts/。全局 `okl` 命令与 `npm -g` 均无此工具。

正确做法：直接读取 `/skills/okl-authoring/registry.yaml`（含 10 stage DAG 定义）与 `okl-authoring/references`，按模板骨架**人工落盘**，并在 log.md 留痕说明 scaffold 命令不可用。

反例（run1 实际发生）：在 `C:/lbyier`、`USERPROFILE`、workspace 做深度 5~6 的全盘搜索找 okl.mjs，并把 `okl.mjs resolve` / `pipeline status` / `describe tree` 逐个试跑报错，白烧大量轮次。

### 第二条：重复读是最大浪费，必须做读缓存

实测重复读率：run1 70%、run3 78%、run4 59%。最热重复文件：

- `code-kb/repos/Langgraph/candidate-flow.md`（run3 读 26 次、run4 读 30 次）
- `sources/Langgraph/graphs/master_graph.py`（run3 读 40 次）
- `sources/Langgraph/graphs/state.py`（run3 读 28 次）
- `sources/Langgraph/config/system_config.py`（run3 读 24 次）
- `skills/okl-authoring/registry.yaml`（run1 读 19 次）

正确做法：每个文件只读一次，读到的结论立即用 `memory__store_note` 落盘为工作记忆，后续步骤用 `memory__read_refs` 取结论而非重读原文；接力新棒先用 `memory__read_refs` 恢复已读清单，禁止重读。

### 第三条：验收即收卷，不要跑满预算

每个 stage 的通过条件是 `exists` 类文件存在性校验。**落盘后立即核验，通过即收卷**，不要继续深挖。

反例（run4 实际发生）：Step #19（global-synthesis，纯汇总）在 48 轮/棒 × 6 棒预算下用了 4 棒才收敛；`index.md` 已于 04:18:27 写入，之后仍继续深挖 Step #22。

预算建议：`max_rounds=16`、`max_step_relays=3`（单步上限 48 轮）。轮次预算是行为天花板，不是需求——给 288 轮它就用 288 轮。

### 第四条：交付物优先级，先产四件套

最终交付物是 `index.md`（13.4KB）、`log.md`（42.5KB）、`global/architecture/system-architecture.md`（17KB）、`global/architecture/coverage.md`（20.8KB）。这四件必须尽早产出，避免被后续深挖挤占预算而缺失。

参考产出规模：252 篇 md / 1142K 字符；flows 六件套 28 组 × 6 篇全齐；submodules 7 组 × 6 篇全齐；global/contracts 7 篇、global/domains 8 篇、global/use-cases 5 篇。

### 第五条：断点恢复从断点后一步继续

`session_id` 直接作为 LangGraph `thread_id`，检查点落在 `data/checkpoints/agent_threads.sqlite`。恢复时 `load_checkpoints` 会捞取已完成的 step_id 并自动跳过。

实测（run4）：恢复 12 个历史检查点 `[1..12]`，首步直接派发 `Step #13`，**未重跑任何已完成步骤**，无资源浪费。

正确做法：复用同一 session_id 重启即可，不要清库重跑；planner 会基于已有计划继续，而不是从头重建。

### 第六条：递归硬上限必须与动态轮次折算

原 `recursion_limit=120` 静态兜底 vs `max_rounds=48` 动态覆盖，缺少折算系数导致硬递归先于软熔断触发（run1 崩溃 12 次、run2 崩溃 6 次）。

修复：新增 `recursion_per_round=4`，运行期按 `max_rounds × recursion_per_round` 折算硬上限（16 轮 → 64，48 轮 → 192），保证软熔断先触发、接力机制接管。run3/run4 崩溃归零。

### 第七条：三层记忆的正确用法

| 层级 | 键 | 路径 | 用法 |
|---|---|---|---|
| 线程级 | session_id = thread_id | data/checkpoints/agent_threads.sqlite | 断点恢复，跳过已完成步骤 |
| 会话级 | runtime_memory/{session_id} | knowledge_vault/10_inbox/runtime_memory/{session_id}/{tier}/information/ | 本会话知识即时落盘并可被 KnowledgeRagMiddleware 召回 |
| 用户级 L3 | (tenant_id, user_id) | data/user_memory/{tenant}/{user_key} | 跨会话长期偏好，经 profile_view 折叠后注入 user_profile['l3_facts']，再由中间件渲染进 rag_context |

实测：run4 同会话召回 10 条相关知识；L3 已为 acme/u_1001 写入 kb_naming_pref 偏好并完成折叠。

## 遗留问题

- worker 仍缺验收即收卷信号，需在 exists 校验通过时主动发 ProcessCulminationSignal
- 接力棒缺已读文件清单强约束，重复读仍有 59%
- 会话内工作记忆反哺已打通，但跨会话 L3 偏好对 planner 的实际指导效果尚未单独验证
