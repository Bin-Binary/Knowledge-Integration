"""控制面：单写者锁与全局单调事务号。读侧不取锁，只消费原子换入的文件。"""
import fcntl
import threading
from contextlib import contextmanager
from pathlib import Path

from .json_io import read_json, write_json_atomic

from ..storage.layout import TX_LEDGER

_PROCESS_LOCK = threading.Lock()


class VaultLock:
    """跨进程 flock + 进程内串行，写事务期间独占。"""

    def __init__(self, lock_file: Path, ledger: Path):
        self._lock_file = lock_file
        self._ledger = ledger
        self._depth = 0
        self._held = False

    @property
    def current_tx(self) -> int:
        return int(read_json(self._ledger, {"tx_seq": 0})["tx_seq"])

    def next_tx(self) -> int:
        """事务号单调递增；须在持锁期间调用。"""
        tx_seq = self.current_tx + 1
        write_json_atomic(self._ledger, {"tx_seq": tx_seq})
        return tx_seq

    @contextmanager
    def exclusive(self):
        if self._depth:  # 同线程重入：复用外层事务，不重复分配事务号
            self._depth += 1
            try:
                yield
            finally:
                self._depth -= 1
            return
        with _PROCESS_LOCK:
            self._lock_file.parent.mkdir(parents=True, exist_ok=True)
            handle = self._lock_file.open("a+")
            try:
                fcntl.flock(handle, fcntl.LOCK_EX)
                self._depth = 1
                self._held = True
                yield
            finally:
                self._depth = 0
                self._held = False
                fcntl.flock(handle, fcntl.LOCK_UN)
                handle.close()

    @contextmanager
    def transaction(self):
        """写事务：持锁并分配 tx_seq。ledger 在首次使用时才创建。"""
        if self._depth:
            yield self.current_tx  # 嵌套调用沿用外层事务号
            return
        with self.exclusive():
            yield self.next_tx()


def open_lock(root: Path) -> VaultLock:
    return VaultLock(root / ".lock", root / "publish" / TX_LEDGER)
