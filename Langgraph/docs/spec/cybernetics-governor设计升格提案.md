# 控制环治理者激活设计：从被动工具到主动调控中枢

> **核心文件**: `Langgraph/infra/cybernetics/protocol.py`
> **设计日期**: 2026-12-16
> **触发报告**: `session-investigation-sess_rqvriknimxpjnivu.md` + `langgraph-kb-timing-analysis.md`
> **根本问题**: 上下文窗口每轮未裁剪 → 消息堆积 → 400 "Unterminated string" 反复发生

---

## 1. 问题诊断：控制环的职责错位

### 1.1 protocol.py 定义的正确理论

`protocol.py` 定义了控制论控制环的三个核心概念：

| 概念 | 协议定义 | 职责 |
|------|----------|------|
| `GovernorActivity` | "拥有绝对控制权威的主动调控活动（施动者）" | 持续监控、设定阈值、强制截断、重注入基线 |
| `OperationalMotive.SUSTAIN_DYNAMIC_BALANCE` | "维持动态稳态（负反馈调节）" | 持续监控并抵消熵增、上下文膨胀与状态漂移 |
| `OperationalMotive.REALIZE_AN_INTENTION` | "实现特定目标意图（目标驱动收敛）" | 主动拆解蓝图、调度资源、执行失败校准，直至收敛到预期终态 |

`GovernorActivity` 的两个关键操作：
- `strip_dimension`: 强制截断并坍缩开放过程为有界事件快照（过程→事件）
- `reinject_baseline`: 校验时效梯度并提取安全的静态残余作为新基准线（事件→下一过程）

### 1.2 实际实现的职责降维

当前实现将 `GovernorActivity` 降维为 **两个 LLM 可选工具**，完全丧失了"绝对控制权威"和"持续监控"能力：

```
protocol.py 定义:     GovernorActivity = 主动调控中枢（持续监控 + 强制截断 + 主动重注入）
                                    ↓ 降维
cybernetics_tools.py: GovernorActivity = 被动工具集（LLM 决定何时调用）
                                    ↓ 进一步断裂
context_window.py:    与 GovernorActivity 完全无关的独立中间件
                      用 crude heuristic (compact_tool_messages) 做上下文裁剪
                      用 round counting 做硬熔断
```

**三重断裂**：

| 断裂点 | 描述 | 后果 |
|--------|------|------|
| **Governor ≠ 中间件** | `context_window.py` 中间件每轮执行，但完全不调用 `GovernorActivity`；`GovernorActivity` 存在于工具中，但只有 LLM 主动调用时才触发 | 上下文裁剪用的是 crude heuristic，不是控制论降维剪切 |
| **降维 ≠ 落盘** | `strip_dimension` 产出 `ReducedEventSnapshot`（含 `imprint_legacy`），但这个快照没有落盘到运行时记忆体，也没有替换消息历史 | 降维产物是一次性的，下一轮消息历史仍然膨胀 |
| **基线注入 ≠ 每轮** | `reinject_baseline` 只在接力时由 dispatcher 文本指示 worker 调用，不是每轮自动注入 | 正常执行期间无基线校验，累积漂移无法检测 |

### 1.3 上下文膨胀的因果链

```
Round 1-7:  LLM 正常执行，每轮调用 read_file/think__reflect_and_plan
            → AIMessage(含 tool_calls JSON) + ToolMessage(含文件内容) 累积
            → compact_tool_messages 仅压缩 >500 字符的 ToolMessage，不压缩 AIMessage
            → 保留最后 12 条消息原始大小
            → 消息总体积逐轮增长

Round 8-10: LLM 开始批量 write_file（6-11 次/轮）
            → AIMessage 的 tool_calls 包含完整 markdown 文件内容（每次 2-5KB）
            → ToolMessage 返回写入确认
            → 单轮新增 6-11 个 AIMessage+ToolMessage 对
            → 消息总体积突破网关 JSON 解析限制

Round 11:   网关返回 400 "Unterminated string"
            → 韧性策略重试同样的超限载荷
            → 3 策略全部失败
            → crash-to-relay 转为接力
            → 接力 worker 从零开始，重新读取文件，再次膨胀
            → 循环
```

**关键缺失**: 在 Round 1-7 的增长期，没有任何机制主动裁剪上下文。`compact_tool_messages` 的 500 字符阈值和 12 条保留窗口是静态的、粗糙的，不感知上下文总体积，不使用控制论降维。

### 1.4 运行时记忆落盘的触发时机问题

当前运行时记忆落盘（`memory__store_note` / `offload_and_seal`）的触发时机：

| 触发点 | 机制 | 频率 |
|--------|------|------|
| `context_window.py` 倒数第二轮 | `offload_nudge` 指示 LLM 调用 `culminate_process` + `memory__store_note` | 1 次/worker（仅最后一棒） |
| `dispatcher.py` 步骤完成 | `offload_and_seal` 自动落盘 | 1 次/步骤 |
| `dispatcher.py` 接力时 | `imprint_legacy` 注入接力上下文 | 1 次/接力 |
| LLM 主动调用 | `memory__store_note` 工具 | 不确定，取决于 LLM |

**问题**: 落盘只在"倒数第二轮"和"步骤完成"时发生。在 Round 1 到 max_rounds-2 之间，记忆体不落盘，上下文不裁剪，消息只增不减。这就是"触发时机只在倒数第二轮"的精确含义。

---

## 2. 控制环与运行时记忆的统一视角

### 2.1 核心洞察

用户的核心洞察是：**控制环的基线注入、运行时记忆落盘、上下文裁剪——这三者是同一件事的三种表现**。

| 表现 | 当前实现 | 本质 |
|------|----------|------|
| 上下文裁剪 | `compact_tool_messages`（截断 ToolMessage） | 将膨胀的消息历史压缩为紧凑表示 |
| 运行时记忆落盘 | `memory__store_note` + `offload_and_seal` | 将工作记忆固化为持久化产物 |
| 控制环基线注入 | `reinject_baseline` | 将固化的事件快照重注入为新基准 |

三者应该统一为控制环的一个完整周期：

```
Process（膨胀的消息历史）
    ↓ strip_dimension（降维剪切）
Event（压缩的事件快照 = imprint_legacy）
    ↓ 落盘（持久化到运行时记忆体）
Baseline（持久化的基线）
    ↓ reinject_baseline（基线重注入）
下一 Process（紧凑的消息历史 + 基线上下文）
```

### 2.2 protocol.py 的正确映射

`GovernorActivity` 的两个动机应该映射到两个主动调控周期：

| 动机 | 映射 | 触发时机 | 操作 |
|------|------|----------|------|
| `SUSTAIN_DYNAMIC_BALANCE` | **每轮负反馈** | 每轮 LLM 响应后 | 测量熵（消息体积）→ 超阈值则 `strip_dimension` → 落盘 → `reinject_baseline` → 替换消息历史 |
| `REALIZE_AN_INTENTION` | **目标驱动收敛** | 每轮 LLM 响应后 | 检测目标条件 → 满足则 `strip_dimension(TARGET_ACHIEVED)` → 触发收卷 |

当前实现只保留了 `REALIZE_AN_INTENTION` 的弱形式（倒数第二轮 nudge），完全缺失 `SUSTAIN_DYNAMIC_BALANCE` 的主动调控。

---

## 3. 设计方案：GovernorActivity 注入中间件

### 3.1 架构变更总览

```
当前:
  context_window.py (独立中间件)
    ├── compact_tool_messages (crude heuristic)
    ├── round counting + hard stop (max_rounds)
    └── offload_nudge (倒数第二轮)
  
  cybernetics_tools.py (LLM 工具)
    ├── culminate_process (LLM 决定调用)
    └── reinject_baseline (LLM 决定调用)

目标:
  context_window.py (治理者激活中间件)
    ├── GovernorActivity (SUSTAIN_DYNAMIC_BALANCE 模式)
    │   ├── 每轮后: 测量熵 → strip_dimension → 落盘 → 替换消息
    │   └── 每轮前: reinject_baseline → 注入基线
    ├── round counting + hard stop (保留，但由 Governor 驱动)
    └── offload_nudge (保留，作为 REALIZE_AN_INTENTION 的弱形式)
  
  cybernetics_tools.py (LLM 工具，保留但降级为补充)
    ├── culminate_process (LLM 主动收卷，与 Governor 协同)
    └── reinject_baseline (LLM 主动校验，与 Governor 协同)
```

### 3.2 核心组件：GovernorContextWindowMiddleware

将 `DeepAgentContextWindowMiddleware` 升级为治理者激活中间件。

#### 3.2.1 每轮负反馈循环（SUSTAIN_DYNAMIC_BALANCE）

```python
# 伪代码：每轮 LLM 响应后的负反馈调控
async def _sustain_dynamic_balance(
    self,
    messages: List[BaseMessage],
    current_round: int,
) -> List[BaseMessage]:
    """SUSTAIN_DYNAMIC_BALANCE: 测量熵增并主动降维裁剪"""
    
    # 1. 测量上下文熵
    total_size = sum(self._estimate_msg_size(m) for m in messages)
    msg_count = len(messages)
    
    # 2. 熵增判定（动态阈值，随轮次递减）
    #    Round 1-4: 容忍较高熵（探索期需要上下文）
    #    Round 5+: 逐步收紧（执行期应聚焦产出）
    entropy_threshold = self._compute_entropy_threshold(current_round, max_rounds)
    
    if total_size <= entropy_threshold:
        return messages  # 熵在安全区间，不干预
    
    # 3. 降维剪切：将旧消息坍缩为事件快照
    #    保留: system + 首条 user + 最近 N 条
    #    剪切: 中间所有消息 → strip_dimension → ReducedEventSnapshot
    head, middle, tail = self._partition_messages(messages, keep_recent=self._keep_recent)
    
    if not middle:
        return messages  # 没有可裁剪的中间部分
    
    # 4. 构造 TargetProcess 存根（携带中间消息的摘要）
    imprint = self._extract_imprint_from_messages(middle)
    process_stub = _CognitiveProcessStub(
        start_time=self._round_start_time,
        risk_profile=ControlRiskProfile.PARAMETRIC_DYNAMIC,
    )
    event = self._governor.strip_dimension(
        process=process_stub,
        trigger=CulminationTrigger.TARGET_ACHIEVED,  # 正常裁剪，非止损
        spatial_span=[self._worker_name],
        imprint_legacy=imprint,
    )
    
    # 5. 落盘到运行时记忆体
    if self._runtime_memory is not None:
        await self._runtime_memory.store_note(
            key=f"{self._worker_name}_round_{current_round}_snapshot",
            content=self._serialize_imprint(imprint),
            metadata={"culminated_at": event.terminal_node_culmination},
        )
    
    # 6. 构造压缩消息替换中间部分
    compacted_msg = HumanMessage(
        content=(
            f"[控制环降维剪切 | Round {current_round} | 原始 {len(middle)} 条消息已坍缩]\n"
            f"已固化印记：{self._summarize_imprint(imprint)}\n"
            f"如需细节，请使用 memory__read_refs 检索。"
        )
    )
    
    return [*head, compacted_msg, *tail]
```

#### 3.2.2 降维剪切的内容提取

```python
def _extract_imprint_from_messages(
    self, messages: List[BaseMessage]
) -> Dict[str, Any]:
    """从消息列表中提取结构化印记（imprint_legacy）"""
    
    verified_files: List[str] = []
    key_findings: List[str] = []
    tool_calls_summary: List[Dict[str, str]] = []
    
    for msg in messages:
        if isinstance(msg, AIMessage):
            for tc in getattr(msg, "tool_calls", None) or []:
                tc_name = tc.get("name", "")
                tc_args = tc.get("args", {})
                
                if tc_name == "write_file":
                    path = tc_args.get("path", "")
                    if path:
                        verified_files.append(path)
                elif tc_name == "read_file":
                    path = tc_args.get("path", "")
                    if path:
                        tool_calls_summary.append({"action": "read", "path": path})
                elif tc_name == "think__reflect_and_plan":
                    # 提取反思摘要
                    plan_text = str(tc_args.get("plan", ""))[:200]
                    if plan_text:
                        key_findings.append(plan_text)
        
        elif isinstance(msg, ToolMessage):
            # 提取工具返回的关键信息
            content = str(msg.content) if msg.content else ""
            if len(content) > 200:
                content = content[:200] + "..."
            tool_calls_summary.append({
                "tool": getattr(msg, "name", "unknown"),
                "result_preview": content,
            })
    
    return {
        "verified_files": list(dict.fromkeys(verified_files)),
        "key_findings": key_findings[-5:],  # 最近 5 条反思
        "tool_calls_summary": tool_calls_summary[-20:],  # 最近 20 条工具调用
        "message_count": len(messages),
    }
```

#### 3.2.3 基线重注入（每轮开始时）

```python
def _reinject_baseline_into_messages(
    self,
    messages: List[BaseMessage],
    last_event: Optional[ReducedEventSnapshot],
) -> List[BaseMessage]:
    """在每轮 LLM 调用前，将最新基线注入消息头部"""
    
    if last_event is None:
        return messages
    
    # 校验基线时效
    safe = self._governor.reinject_baseline(last_event)
    if safe is None:
        # 基线过期，注入反噬警告
        warning = HumanMessage(
            content=(
                "[控制论警告] 上一轮基线已过期（印记反噬），"
                "严禁凭记忆猜想已完成的工作，请重新核验当前状态。"
            )
        )
        return [messages[0], warning, *messages[1:]]  # system + warning + rest
    
    # 注入鲜活基线
    baseline_msg = HumanMessage(
        content=(
            f"[控制环基线注入 | 时效校验通过]\n"
            f"已固化成果：{safe.get('verified_files', [])}\n"
            f"关键发现：{safe.get('key_findings', [])}\n"
            f"请基于上述基线继续推进，严禁重复已完成的操作。"
        )
    )
    return [messages[0], baseline_msg, *messages[1:]]
```

#### 3.2.4 熵测量与动态阈值

```python
def _estimate_msg_size(self, msg: BaseMessage) -> int:
    """估算单条消息的 JSON 序列化体积（字节）"""
    size = 0
    content = getattr(msg, "content", "")
    if isinstance(content, str):
        size += len(content.encode("utf-8"))
    
    # AIMessage 的 tool_calls 是 400 错误的主要来源
    if isinstance(msg, AIMessage):
        for tc in getattr(msg, "tool_calls", None) or []:
            tc_json = json.dumps(tc, ensure_ascii=False)
            size += len(tc_json.encode("utf-8"))
    
    # ToolMessage 的 content 也可能很大
    if isinstance(msg, ToolMessage):
        content_str = str(msg.content) if msg.content else ""
        size += len(content_str.encode("utf-8"))
    
    return size

def _compute_entropy_threshold(self, current_round: int, max_rounds: int) -> int:
    """动态熵阈值：随轮次推进逐步收紧"""
    # 基础阈值：32KB（约 8K tokens 的 JSON）
    base_threshold = 32 * 1024
    
    # 探索期（前 1/3 轮次）：宽松
    # 执行期（中 1/3）：标准
    # 收口期（后 1/3）：严格
    if max_rounds <= 0:
        return base_threshold
    
    phase = current_round / max_rounds
    if phase < 0.33:
        return int(base_threshold * 1.5)  # 48KB
    elif phase < 0.66:
        return base_threshold  # 32KB
    else:
        return int(base_threshold * 0.75)  # 24KB
```

### 3.3 中间件执行流程（修改后）

```python
async def awrap_model_call(
    self,
    request: ModelRequest,
    handler: Callable[[ModelRequest], Awaitable[ModelResponse]],
) -> ModelResponse:
    raw_msgs = getattr(request, "messages", None) or []
    
    # ... round counting (保留现有逻辑) ...
    
    # === NEW: 每轮前基线重注入 ===
    compacted_msgs = self._reinject_baseline_into_messages(raw_msgs, self._last_event)
    
    # === 保留: compact_tool_messages 作为兜底 ===
    compacted_msgs = compact_tool_messages(
        compacted_msgs,
        keep_recent=self._keep_recent,
        tool_msg_threshold=self._tool_msg_threshold,
    )
    
    # ... 保留: 最后一轮硬熔断 + 倒数第二轮 offload_nudge ...
    
    resp = await handler(effective_request)
    
    # === NEW: 每轮后负反馈调控 ===
    if self._enable_governor:
        response_msgs = getattr(resp, "messages", None) or [resp]
        # 测量熵并决定是否降维剪切
        balanced_msgs = await self._sustain_dynamic_balance(
            [*compacted_msgs, *response_msgs],
            current_round,
        )
        # 如果发生了裁剪，更新 _last_event 供下一轮使用
        if len(balanced_msgs) < len(compacted_msgs) + len(response_msgs):
            self._last_event = self._current_event  # 设置为本次降维产出的事件快照
    
    return resp
```

### 3.4 GovernorActivity 实例化

```python
class DeepAgentContextWindowMiddleware(AgentMiddleware):
    def __init__(
        self,
        *,
        worker_name: str,
        keep_recent: int = 12,
        tool_msg_threshold: int = 500,
        enable_nudge: bool = True,
        max_rounds: Optional[int] = None,
        disable_subagents: bool = False,
        # NEW: 治理者激活参数
        enable_governor: bool = True,
        governor: Optional[BaseGovernorActivity] = None,
        runtime_memory: Optional[RuntimeMemoryProtocol] = None,
    ) -> None:
        super().__init__()
        # ... 原有参数 ...
        self._enable_governor = enable_governor
        self._governor = governor or BaseGovernorActivity(
            motive=OperationalMotive.SUSTAIN_DYNAMIC_BALANCE,
        )
        self._runtime_memory = runtime_memory
        self._last_event: Optional[ReducedEventSnapshot] = None
        self._current_event: Optional[ReducedEventSnapshot] = None
```

### 3.5 与现有工具的协同

| 组件 | 修改前 | 修改后 |
|------|--------|--------|
| `context_window.py` | 独立中间件，crude heuristic | 治理者激活中间件，每轮负反馈 + 基线注入 |
| `cybernetics_tools.py` | LLM 工具，主动调用 | **保留**，但降级为补充机制（LLM 可主动收卷，但 Governor 已自动裁剪） |
| `compact_tool_messages` | 主要裁剪手段 | **降级为兜底**，在 Governor 裁剪后再做一次 ToolMessage 粗压缩 |
| `offload_nudge` | 倒数第二轮触发 | **保留**，与 Governor 的 `REALIZE_AN_INTENTION` 协同 |
| `dispatcher.py` 接力 | 文本指示 worker 调用 `reinject_baseline` | **保留**，但接力 worker 的中间件会自动注入基线 |
| `runner.py` | 透明传递 | 需传递 `runtime_memory` 给中间件 |

### 3.6 与运行时记忆体的集成

当前运行时记忆体（`RuntimeMemoryProtocol`）只在步骤完成和接力时落盘。修改后，每轮降维剪切也会落盘：

```
Round 1-4 (探索期):
  每轮后: Governor 测量熵 → 未超阈值 → 不裁剪 → 不落盘
  消息历史正常增长

Round 5 (执行期开始):
  每轮后: Governor 测量熵 → 超阈值 → strip_dimension → 落盘 snapshot → 替换消息
  消息历史从 30 条压缩为 15 条（head + 1 compacted + tail 12）
  runtime_memory 中存入 round_5_snapshot

Round 6:
  每轮前: reinject_baseline(round_5_snapshot) → 注入基线
  每轮后: Governor 测量熵 → 超阈值 → strip_dimension → 落盘 snapshot
  ...

Round 10 (write_file 批量写入):
  每轮前: reinject_baseline(round_9_snapshot) → 注入基线
  LLM 生成 6x write_file
  每轮后: Governor 测量熵 → 大幅超阈值（write_file 的 tool_calls 膨胀）
          → strip_dimension → 将 write_file 的 AIMessage 坍缩为印记（保留 verified_files）
          → 落盘 snapshot → 替换消息
  Round 11: 消息历史仍然紧凑 → 不触发 400
```

---

## 4. 实施路线

### 4.1 Phase 1: Governor 注入中间件（核心修复）

| 文件 | 修改内容 | 优先级 |
|------|----------|--------|
| `context_window.py` | 注入 `BaseGovernorActivity`，实现 `_sustain_dynamic_balance` + `_reinject_baseline_into_messages` | P0 |
| `context_window.py` | 实现 `_estimate_msg_size` + `_compute_entropy_threshold` | P0 |
| `context_window.py` | 实现 `_extract_imprint_from_messages` | P0 |
| `subagents.py` | `build_worker_middlewares` 传递 `runtime_memory` 到中间件构建上下文 | P0 |
| `registry.py` | `MiddlewareBuildContext` 增加 `runtime_memory` 字段 | P0 |

### 4.2 Phase 2: AIMessage tool_calls 裁剪（400 根因修复）

| 文件 | 修改内容 | 优先级 |
|------|----------|--------|
| `context_window.py` | `compact_tool_messages` 增加 AIMessage tool_calls 压缩（当前只压缩 ToolMessage） | P0 |
| `context_window.py` | 降维剪切时，将 AIMessage 的 tool_calls 提取为 `tool_calls_summary`，不保留原始 JSON | P0 |

### 4.3 Phase 3: 控制论闭环完善

| 文件 | 修改内容 | 优先级 |
|------|----------|--------|
| `activity.py` | `BaseGovernorActivity` 增加 `measure_entropy` 方法（测量过程熵） | P1 |
| `protocol.py` | `GovernorActivity` 协议增加 `measure_entropy` 方法签名 | P1 |
| `cybernetics_tools.py` | `culminate_process` 工具与 Governor 的 `_last_event` 协同（LLM 主动收卷时更新中间件状态） | P1 |

### 4.4 Phase 4: 验证与调优

| 验证项 | 方法 | 预期 |
|--------|------|------|
| 400 次数 | 运行新会话，统计 400 错误 | 从 5 次 → 0 次 |
| 消息体积 | 每轮日志记录 `_estimate_msg_size` | 不超过动态阈值 |
| 降维剪切频率 | 日志记录 strip_dimension 调用 | 探索期 0 次，执行期 1-3 次/worker |
| 接力成功率 | 日志统计 | 从 25% → 80%+ |
| Pipeline 完成度 | 统计完成步骤数 | 从 2/11 → 8/11+ |

---

## 5. 风险与缓解

| 风险 | 描述 | 缓解 |
|------|------|------|
| 过度裁剪导致上下文丢失 | Governor 在探索期裁剪过多，丢失关键上下文 | 探索期阈值宽松（1.5x），只裁剪超阈值部分；保留 head + tail 12 条 |
| 降维剪切信息损失 | `imprint_legacy` 无法完全替代原始消息 | 关键信息（verified_files, key_findings, tool_calls_summary）已提取；LLM 可通过 `memory__read_refs` 检索完整快照 |
| 性能开销 | 每轮测量熵 + 降维剪切增加 CPU 开销 | 熵测量是 O(n) 字符串长度求和，开销极小；降维剪切仅在超阈值时触发 |
| 基线反噬误判 | `reinject_baseline` 的 1800s 阈值对正常轮次过严 | 正常轮次间隔 < 60s，远低于 1800s；只有接力场景才会超阈值 |

---

## 6. 与 protocol.py 的完整对应关系

| protocol.py 定义 | 当前实现 | 目标实现 |
|-----------------|----------|----------|
| `GovernorActivity` = "绝对控制权威的主动调控活动" | 被动工具（LLM 决定调用） | 主动中间件（每轮自动执行） |
| `SUSTAIN_DYNAMIC_BALANCE` = "持续监控并抵消熵增、上下文膨胀" | 未实现 | `_sustain_dynamic_balance`（每轮后测量+裁剪） |
| `REALIZE_AN_INTENTION` = "主动拆解蓝图、调度资源、执行失败校准" | 弱形式（offload_nudge 倒数第二轮） | 保留 offload_nudge + Governor 目标检测 |
| `strip_dimension` = "强制截断并坍缩开放过程为有界事件快照" | 仅在 culminate_process 工具中 | 每轮超阈值时自动调用 |
| `reinject_baseline` = "校验时效梯度并提取安全的静态残余作为新基准线" | 仅在接力时 dispatcher 文本指示 | 每轮前自动调用 |
| `ImprintReflectionCounterBite` = "误将过时的历史记忆当成鲜活状态" | 仅在接力 2 中触发 1 次 | 每轮基线注入时自动校验 |
| `ProcessTyrannyInundation` = "下游并发过程产生的信息流速超出消化上限" | 仅在 stripping hook 的 on_error 中 | Governor 的熵阈值检测是前置防线 |

---

## 7. 结论

`protocol.py` 定义的控制论框架是正确的，但实现将其降维为被动工具，导致：

1. **上下文窗口无主动裁剪** → 消息堆积 → 400 错误反复发生
2. **运行时记忆落盘延迟** → 只在倒数第二轮触发 → 前面积累的上下文无法压缩
3. **基线注入不连续** → 只在接力时发生 → 正常执行期间无状态校验
4. **控制环沦为工具** → GovernorActivity 丧失"绝对控制权威" → 无法主动维持稳态

修复的核心是将 `GovernorActivity` 注入到 `context_window.py` 中间件，使其在 `SUSTAIN_DYNAMIC_BALANCE` 模式下每轮主动测量熵、降维剪切、落盘、重注入基线。这将：

- **从源头消除 400 错误**（消息体积不再无限增长）
- **统一三个概念**（上下文裁剪 = 记忆落盘 = 基线注入）
- **激活控制环的完整职责**（负反馈调节 + 目标驱动收敛）
- **使 protocol.py 的理论成为实现的直接映射**
