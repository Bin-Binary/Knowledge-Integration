# /components/planning/event_tracker.py
from __future__ import annotations

import asyncio
import uuid
from typing import Callable, List, Optional, Set, Tuple

from infra.event_bus import EventBusCatalog
from schemas.planning_events import TodoCompletedEvent, TodoFailedEvent

class PlanExecutionMonitor:
    """
    纯事件驱动检查点监视器：
    仅通过 AsyncEventBus 订阅 TodoCompletedEvent / TodoFailedEvent，
    让统筹者完全无需持有 TaskDispatcher 引用即可感知全局执行进度与异常反馈。
    """

    def __init__(
        self,
        *,
        session_id: str,
        plan_version: int,
        expected_step_ids: Set[int],
        on_step_completed: Optional[Callable[[TodoCompletedEvent], None]] = None,
        on_step_failed: Optional[Callable[[TodoFailedEvent], None]] = None,
    ) -> None:
        self._session_id = session_id
        self._version = plan_version
        self._expected: Set[int] = set(expected_step_ids)
        self._done: Set[int] = set()
        self._on_completed = on_step_completed
        self._on_failed = on_step_failed
        self._token = uuid.uuid4().hex[:8]
        self._done_sid = f"_plan_mon_done_{self._token}"
        self._fail_sid = f"_plan_mon_fail_{self._token}"
        self._settled = asyncio.Event()
        self.completed: List[TodoCompletedEvent] = []
        self.failed: List[TodoFailedEvent] = []

    async def wait_until_settled(
        self,
        *,
        publish_plan_coro,
        timeout_sec: float = 600.0,
    ) -> Tuple[List[TodoCompletedEvent], List[TodoFailedEvent]]:
        async def _on_done(evt: TodoCompletedEvent) -> None:
            if evt.session_id != self._session_id or evt.plan_version != self._version:
                return
            self.completed.append(evt)
            self._done.add(evt.step_id)
            if self._on_completed is not None:
                self._on_completed(evt)
            if self._expected.issubset(self._done):
                self._settled.set()

        async def _on_fail(evt: TodoFailedEvent) -> None:
            if evt.session_id != self._session_id or evt.plan_version != self._version:
                return
            self.failed.append(evt)
            if self._on_failed is not None:
                self._on_failed(evt)
            self._settled.set()

        EventBusCatalog.subscribe(TodoCompletedEvent, subscriber_id=self._done_sid)(_on_done)
        EventBusCatalog.subscribe(TodoFailedEvent, subscriber_id=self._fail_sid)(_on_fail)
        try:
            await publish_plan_coro
            if self._expected:
                await asyncio.wait_for(self._settled.wait(), timeout=timeout_sec)
            return list(self.completed), list(self.failed)
        finally:
            EventBusCatalog._SUBSCRIPTIONS.pop(self._done_sid, None)
            EventBusCatalog._SUBSCRIPTIONS.pop(self._fail_sid, None)
