# /infra/checkpoint/backends.py
"""内置检查点后端打开器：memory（纯内存）/ sqlite（线程级持久化）。"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator, Optional

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver

from infra.checkpoint.registry import CheckpointBackendRegistry

logger = logging.getLogger(__name__)


@CheckpointBackendRegistry.register("memory")
@asynccontextmanager
async def open_memory_backend() -> AsyncIterator[BaseCheckpointSaver]:
    """纯内存后端：进程重启即丢，仅供本地调试与单测"""
    saver = MemorySaver()
    logger.info("[Checkpoint] 使用内存后端（进程重启后线程态丢失）")
    yield saver


@CheckpointBackendRegistry.register("sqlite")
@asynccontextmanager
async def open_sqlite_backend(sqlite_path: str) -> AsyncIterator[BaseCheckpointSaver]:
    """SQLite 后端：连接随 lifespan 生命周期打开与关闭，禁止每请求新建"""
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

    db_path = Path(sqlite_path).expanduser()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    async with AsyncSqliteSaver.from_conn_string(str(db_path)) as saver:
        logger.info("[Checkpoint] 使用 SQLite 后端: %s", db_path)
        yield saver


__all__ = ["open_memory_backend", "open_sqlite_backend"]
