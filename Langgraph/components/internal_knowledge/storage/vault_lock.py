# /components/internal_knowledge/storage/vault_lock.py
"""库写锁：进程内 RLock 串行 + 跨进程操作系统文件锁（单写者 / 多读者）。

线程级锁只在本进程内生效；多进程（多 Agent 会话、CLI 与后台任务并行）同时写同一库根时，
必须叠加操作系统级文件锁才能保证「先读后写」事务不被交叉穿插。
"""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from types import TracebackType
from typing import BinaryIO, Optional, Type

LOCK_FILENAME = ".vault.lock"
DEFAULT_TIMEOUT_SECONDS = 30.0
POLL_INTERVAL_SECONDS = 0.05
LOCK_REGION_BYTES = 1


class VaultLockTimeout(RuntimeError):
    """等待库写锁超时（另一进程长期持有写锁）"""


class VaultFileLock:
    """可重入的跨进程排他锁：`with VaultFileLock(root): ...` 包裹整个写事务"""

    def __init__(self, root: Path | str, timeout: float = DEFAULT_TIMEOUT_SECONDS) -> None:
        self._path = Path(root) / LOCK_FILENAME
        self._timeout = timeout
        self._thread_lock = threading.RLock()
        self._handle: Optional[BinaryIO] = None
        self._depth = 0

    @property
    def lock_path(self) -> Path:
        """锁文件物理路径（固定落于库根，不进入任何归档目录）"""
        return self._path

    def acquire(self) -> "VaultFileLock":
        """获取写锁：线程内可重入，跨进程以 LK_NBLCK / flock 轮询直到超时"""
        self._thread_lock.acquire()
        if self._depth == 0:
            try:
                self._open_and_lock()
            except BaseException:
                self._thread_lock.release()
                raise
        self._depth += 1
        return self

    def release(self) -> None:
        """释放写锁：引用计数归零时才真正解锁并关闭句柄"""
        if self._depth == 0:
            return
        self._depth -= 1
        if self._depth == 0:
            self._close_and_unlock()
        self._thread_lock.release()

    def __enter__(self) -> "VaultFileLock":
        return self.acquire()

    def __exit__(
        self,
        exc_type: Optional[Type[BaseException]],
        exc: Optional[BaseException],
        tb: Optional[TracebackType],
    ) -> None:
        self.release()

    def _open_and_lock(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._handle = open(self._path, "a+b")
        deadline = time.monotonic() + self._timeout
        while not self._try_lock():
            if time.monotonic() >= deadline:
                self._handle.close()
                self._handle = None
                raise VaultLockTimeout(
                    f"等待库写锁超时（{self._timeout:.1f}s）：{self._path}"
                )
            time.sleep(POLL_INTERVAL_SECONDS)

    def _try_lock(self) -> bool:
        handle = self._handle
        if handle is None:
            return False
        try:
            handle.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, LOCK_REGION_BYTES)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            return False

    def _close_and_unlock(self) -> None:
        handle = self._handle
        self._handle = None
        if handle is None:
            return
        try:
            handle.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, LOCK_REGION_BYTES)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            handle.close()