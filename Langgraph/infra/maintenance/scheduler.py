# /infra/maintenance/scheduler.py
"""定时维护调度（D4 会话 GC / D10 用户画像折叠）：按 HH:MM 每日触发，与启动扫描共用同一任务实例"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Any, Optional, Protocol, runtime_checkable

logger = logging.getLogger(__name__)


@runtime_checkable
class MaintenanceTask(Protocol):
    """维护任务最小契约：同步 `run()` 由调度器放入线程池执行，避免阻塞事件循环"""

    def run(self) -> Any:
        ...


class GcScheduler:
    """轻量协程调度器：不引入外部调度库，避免为单一定时任务拉入依赖"""

    def __init__(self, task: MaintenanceTask, cron: str, *, name: str = "maintenance") -> None:
        self._task_obj = task
        self._cron = cron
        self._name = name
        self._task: Optional[asyncio.Task] = None
        self._stop = asyncio.Event()

    def next_run_at(self, now: Optional[datetime] = None) -> datetime:
        now = now or datetime.now()
        hour, minute = (int(part) for part in self._cron.split(":"))
        candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if candidate <= now:
            candidate += timedelta(days=1)
        return candidate

    async def start(self) -> None:
        if self._task is not None:
            return
        self._stop.clear()
        self._task = asyncio.create_task(self._loop(), name=f"{self._name}-scheduler")
        logger.info("%s 定时任务已启动，每日 %s 触发", self._name, self._cron)

    async def stop(self) -> None:
        self._stop.set()
        task = self._task
        self._task = None
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    async def _loop(self) -> None:
        while not self._stop.is_set():
            wait_seconds = max(1.0, (self.next_run_at() - datetime.now()).total_seconds())
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=wait_seconds)
                return
            except asyncio.TimeoutError:
                pass
            try:
                await asyncio.to_thread(self._task_obj.run)
            except Exception as exc:
                logger.warning("%s 定时执行失败: %s", self._name, exc)