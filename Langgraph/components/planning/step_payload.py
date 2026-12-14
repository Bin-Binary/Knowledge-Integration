# components/planning/step_payload.py
from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
from typing import Any, Dict, List, Optional, Set

from protocols import RuntimeMemoryProtocol
from schemas import RouteContext
from schemas.plan import ExecutionPlan, PlanStep, StepExecutionRecord

logger = logging.getLogger(__name__)

_MEMORY_REF_RE = re.compile(r"(info_[a-f0-9]{8,32})")
_OFFLOAD_THRESHOLD_CHARS = 10_000


class StepPayloadManager:
    """单步载荷处理器：负责前后置上下文注入、并发会话隔离与 <=10K 热传 / >10K 同步外置降维"""

    def __init__(self, runtime_memory: Optional[RuntimeMemoryProtocol] = None) -> None:
        self._memory = runtime_memory
        self._bg_tasks: Set[asyncio.Task[Any]] = set()

    def build_step_context(
        self,
        base_context: RouteContext,
        plan: ExecutionPlan,
        step: PlanStep,
        completed: Dict[int, StepExecutionRecord],
    ) -> RouteContext:
        lines = [
            f"【全局目标】{plan.goal}",
            f"【当前子任务 (Step #{step.step_id})】{step.description}",
        ]
        if step.expected_output:
            lines.append(f"【期望产出】{step.expected_output}")
        if step.tool_hints:
            lines.append(f"【建议工具】{', '.join(step.tool_hints)}")

        for dep_id in step.depends_on:
            dep = completed.get(dep_id)
            if dep is None:
                continue
            if dep.inline_output:
                lines.append(f"【前置 Step #{dep_id} 产出结果】\n{dep.inline_output}")
            elif dep.output_memory_refs:
                refs = json.dumps(dep.output_memory_refs, ensure_ascii=False)
                lines.append(f"【前置 Step #{dep_id} 外置引用】首轮请调用 `memory__read_refs({refs})` 加载全文。")

        isolated_sid = f"{base_context.session_id}:v{plan.plan_version}_s{step.step_id}_{uuid.uuid4().hex[:6]}"
        return base_context.model_copy(update={"session_id": isolated_sid, "current_input": "\n\n".join(lines)})

    async def offload_and_seal(
        self,
        session_id: str,
        step: PlanStep,
        worker_id: str,
        raw_output: str,
    ) -> StepExecutionRecord:
        existing_refs = list(dict.fromkeys(_MEMORY_REF_RE.findall(raw_output)))
        clean = raw_output.strip()
        first_line = next((ln.strip() for ln in clean.splitlines() if ln.strip()), "")
        brief = first_line[:80] or f"Step #{step.step_id} 执行完成"

        if len(clean) <= _OFFLOAD_THRESHOLD_CHARS or self._memory is None:
            if self._memory is not None and clean:
                task = asyncio.create_task(self._bg_store(session_id, f"step_{step.step_id}_{worker_id}", brief, clean))
                self._bg_tasks.add(task)
                task.add_done_callback(self._bg_tasks.discard)
            return StepExecutionRecord(
                step_id=step.step_id,
                assigned_node=worker_id,
                brief_summary=clean[:200].replace("\n", " "),
                inline_output=clean,
                output_memory_refs=existing_refs,
            )

        ref_handle = await self._memory.store_note(
            session_id=session_id, topic=f"step_{step.step_id}_{worker_id}", summary=brief, content=clean
        )
        merged_refs = list(dict.fromkeys([*existing_refs, *_MEMORY_REF_RE.findall(ref_handle)]))
        return StepExecutionRecord(
            step_id=step.step_id,
            assigned_node=worker_id,
            brief_summary=f"{brief}（超长产物已外置降维: {', '.join(merged_refs)}）",
            inline_output=None,
            output_memory_refs=merged_refs,
        )

    async def _bg_store(self, session_id: str, topic: str, summary: str, content: str) -> None:
        try:
            await self._memory.store_note(session_id=session_id, topic=topic, summary=summary, content=content)  # type: ignore[union-attr]
        except Exception as exc:
            logger.debug("[StepPayload] 后台异步落盘跳过: %s", exc)

# components/planning/step_payload.py 末尾追加：

    async def save_checkpoint(self, session_id: str, record: StepExecutionRecord) -> None:
        """将单步封存记录持久化至 SessionVaultPool"""
        if self._memory is not None and hasattr(self._memory, "dispatch_op"):
            await self._memory.dispatch_op(  # type: ignore[attr-defined]
                "save_step_checkpoint",
                session_id=session_id,
                step_id=record.step_id,
                record_json=record.model_dump_json(),
            )

    async def load_checkpoints(self, session_id: str, step_ids: List[int]) -> Dict[int, StepExecutionRecord]:
        """冷启动状态水合：按 step_ids 从 SessionVaultPool 精确恢复历史已完成记录"""
        if self._memory is None or not hasattr(self._memory, "dispatch_op") or not step_ids:
            return {}
        raw_map: Dict[int, str] = await self._memory.dispatch_op(  # type: ignore[attr-defined]
            "load_step_checkpoints",
            session_id=session_id,
            step_ids=step_ids,
        )
        restored: Dict[int, StepExecutionRecord] = {}
        for sid, json_str in raw_map.items():
            try:
                restored[sid] = StepExecutionRecord.model_validate_json(json_str)
            except Exception as exc:
                logger.warning("[StepPayload] 检查点反序列化跳过 (step=%d): %s", sid, exc)
        return restored
