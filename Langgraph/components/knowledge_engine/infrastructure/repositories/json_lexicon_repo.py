import time
import json
import queue
import threading
from pathlib import Path
from typing import Dict, Literal, Tuple
from trigger_extractor.domain.models import MWEEntry


class JsonLexiconRepository:
    """
    知识引擎全局共享词表仓储（自带防幻觉观察期与自动转正门禁）
    - status == "auto_learned": 处于观察期，需多次独立验证累积 hit_count，暂不走 L1 免检直推
    - status == "verified":     人工预置或通过多次交叉验证自动转正，允许 L1 命中直推
    """

    def __init__(
        self,
        mwe_file: str | Path,
        lu_file: str | Path,
        promotion_threshold: int = 3, # 被ai选取的晋升阈值，>3; status == "auto_learned" -> status == "verified"
        zombie_ttl_days: int = 30,  # 观察期条目超过 30 天未再次命中即视为僵尸清理
    ):
        self._mwe_path = Path(mwe_file)
        self._lu_path = Path(lu_file)
        self._promotion_threshold = promotion_threshold
        self._mwe_path.parent.mkdir(parents=True, exist_ok=True)
        self._lu_path.parent.mkdir(parents=True, exist_ok=True)

        self._zombie_ttl_seconds = zombie_ttl_days * 86400

        self._lock = threading.RLock()
        self._queue: queue.Queue = queue.Queue()
        self._stop_event = threading.Event()

        self._mwe_store = self._prune_zombies(self._load_json(self._mwe_path))
        self._lu_store = self._prune_zombies(self._load_json(self._lu_path))

        self._worker = threading.Thread(
            target=self._background_writer, name="LexiconAsyncWriter", daemon=True
        )
        self._worker.start()

    # =========================================================================
    # 1. LexiconProvider：仅加载 status == "verified" 的条目进入 L1 免检直推
    # =========================================================================
    def get_known_mwes(self) -> Dict[str, MWEEntry]:
        with self._lock:
            return {
                pattern_key: MWEEntry(
                    pattern_key=pattern_key,
                    pos=meta["pos"],
                    is_contiguous=bool(meta.get("is_contiguous", True)),
                )
                for pattern_key, meta in self._mwe_store.items()
                if meta.get("status") == "verified"
            }

    def get_active_lus(self) -> Dict[Tuple[str, str], str]:
        with self._lock:
            result: Dict[Tuple[str, str], str] = {}
            for canonical_lu, meta in self._lu_store.items():
                if meta.get("status") != "verified":
                    continue
                surface = meta.get("surface_form")
                pos = meta.get("pos")
                if surface and pos:
                    result[(surface, pos)] = canonical_lu
            return result

    # =========================================================================
    # 2. LexiconUpdater：异步写入并执行基于 status 的自动晋升门禁
    # =========================================================================
    def enqueue_update(
        self,
        lexicon_type: Literal["MWE", "LU"],
        entry_key: str,
        metadata: dict,
        context_sentence: str,
    ) -> None:
        if not self._stop_event.is_set():
            self._queue.put((lexicon_type, entry_key, metadata, context_sentence))

    def flush(self) -> None:
        self._queue.join()

    def _background_writer(self) -> None:
        while not self._stop_event.is_set():
            try:
                lexicon_type, entry_key, metadata, context_sentence = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue

            try:
                with self._lock:
                    if lexicon_type == "MWE":
                        self._upsert_with_promotion(self._mwe_store, entry_key, metadata, context_sentence)
                        self._atomic_write(self._mwe_path, self._mwe_store)
                    elif lexicon_type == "LU":
                        self._upsert_with_promotion(self._lu_store, entry_key, metadata, context_sentence)
                        self._atomic_write(self._lu_path, self._lu_store)
            finally:
                self._queue.task_done()

    def _prune_zombies(self, store: Dict[str, dict]) -> Dict[str, dict]:
        """启动时惰性清理：淘汰长期未复现的 auto_learned 僵尸条目"""
        now = time.time()
        cleaned = {}
        for key, meta in store.items():
            if meta.get("status") == "verified":
                cleaned[key] = meta
                continue
            last_seen = meta.get("last_seen_at", now)
            if (now - last_seen) <= self._zombie_ttl_seconds:
                cleaned[key] = meta
        return cleaned

    def _upsert_with_promotion(
        self, store: Dict[str, dict], key: str, metadata: dict, context: str
    ) -> None:
        now = time.time()
        if key in store:
            entry = store[key]
            entry["hit_count"] = entry.get("hit_count", 1) + 1
            entry["last_seen_at"] = now  # 刷新活跃时间，续命
            if (
                entry.get("status") == "auto_learned"
                and entry["hit_count"] >= self._promotion_threshold
            ):
                entry["status"] = "verified"
        else:
            store[key] = {
                **metadata,
                "status": "auto_learned",
                "hit_count": 1,
                "last_seen_at": now,
                "sample_context": context,
            }

    @staticmethod
    def _load_json(path: Path) -> Dict[str, dict]:
        if not path.exists():
            return {}
        content = path.read_text(encoding="utf-8").strip()
        return json.loads(content) if content else {}

    @staticmethod
    def _atomic_write(path: Path, data: Dict[str, dict]) -> None:
        tmp_path = path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp_path.replace(path)
