# components/planning/todo_board.py
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Dict, List, Literal, Optional, Set

from infra import emit_component_status
from schemas.plan import PlanStep

TodoState = Literal["pending", "running", "completed", "failed"]

_STATE_ICON: Dict[TodoState, str] = {
    "pending": "⏳",
    "running": "🔄",
    "completed": "✅",
    "failed": "❌",
}


class TodoEventStreamBridge:
    """轻量旁路队列监听器：将 TodoProgressBoard 的实时渲染快照桥接至 PlanAndSolveAgent.stream() SSE 流"""

    _SUBSCRIBERS: Dict[str, Set[asyncio.Queue[Optional[str]]]] = {}

    @classmethod
    def subscribe(cls, session_id: str) -> asyncio.Queue[Optional[str]]:
        q: asyncio.Queue[Optional[str]] = asyncio.Queue()
        cls._SUBSCRIBERS.setdefault(session_id, set()).add(q)
        return q

    @classmethod
    def unsubscribe(cls, session_id: str, queue: asyncio.Queue[Optional[str]]) -> None:
        subs = cls._SUBSCRIBERS.get(session_id)
        if subs is not None:
            subs.discard(queue)
            if not subs:
                cls._SUBSCRIBERS.pop(session_id, None)

    @classmethod
    def publish(cls, session_id: Optional[str], rendered_markdown: str) -> None:
        if not session_id:
            return
        for q in cls._SUBSCRIBERS.get(session_id, ()):
            q.put_nowait(rendered_markdown)

    @classmethod
    def close_session(cls, session_id: Optional[str]) -> None:
        if not session_id:
            return
        for q in cls._SUBSCRIBERS.get(session_id, ()):
            q.put_nowait(None)


@dataclass
class TodoProgressBoard:
    """前端实时 Todo 进度看板（随 plan_version 渲染 PlanStep 结构化清单与完成度）"""

    goal: str
    plan_version: int
    steps: List[PlanStep]
    session_id: Optional[str] = None
    statuses: Dict[int, TodoState] = field(default_factory=dict)
    notes: Dict[int, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for s in self.steps:
            self.statuses.setdefault(s.step_id, "pending")

    def mark_running(self, step_id: int) -> None:
        self.statuses[step_id] = "running"
        self.emit()

    def mark_completed(self, step_id: int, brief: str = "") -> None:
        self.statuses[step_id] = "completed"
        if brief:
            self.notes[step_id] = brief[:80]
        self.emit()

    def mark_failed(self, step_id: int, err: str = "") -> None:
        self.statuses[step_id] = "failed"
        if err:
            self.notes[step_id] = err[:80]
        self.emit()

    def emit(self) -> None:
        total = len(self.steps)
        done = sum(1 for st in self.statuses.values() if st == "completed")
        lines: List[str] = [
            f"\n📋 **执行计划与实时进度 (v{self.plan_version} | {done}/{total})** — 目标：{self.goal}"
        ]
        for s in self.steps:
            st = self.statuses.get(s.step_id, "pending")
            icon = _STATE_ICON[st]
            dep_str = (
                f" *(依赖: {','.join(f'#{d}' for d in s.depends_on)})*"
                if s.depends_on
                else ""
            )
            note_str = f" — `{self.notes[s.step_id]}`" if s.step_id in self.notes else ""
            lines.append(
                f"- {icon} **[Step #{s.step_id}]** `{s.assigned_node}`: {s.description}{dep_str}{note_str}"
            )
        rendered = "\n".join(lines) + "\n"
        emit_component_status(rendered, phase="todo_progress")
        TodoEventStreamBridge.publish(self.session_id, rendered)