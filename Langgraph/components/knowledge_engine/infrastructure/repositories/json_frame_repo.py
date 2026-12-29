import time
import json
import queue
import threading
from pathlib import Path
from typing import Dict, List, Optional

# 在 JsonFrameRepository 顶部新增：主动正向关系 -> 反向镜像标签映射（不入库，仅内存推导）
REVERSE_RELATION_LABELS: Dict[str, Optional[str]] = {
    "Inherits from": "Is Inherited by",
    "Uses": "Is Used by",
    "Subframe of": "Has Subframe(s)",
    "Precedes": "Is Preceded by",
    "Perspective on": "Is Perspectivized in",
    "Is Causative of": None,
    "Is Inchoative of": None,
    "See also": "See also",
}

class JsonFrameRepository:
    """
    场景本体层仓储（零领域模型耦合，纯原生 dict 进出）
    - 持久化路径: frames_dir/{frame_name}.json
    - 内存主索引: frame_name -> frame_dict
    - 内存倒排索引: canonical_lu -> List[frame_name]
    - 自动生命周期: auto_learned 达标晋升 verified + 僵尸 TTL 惰性清理
    """

    def __init__(
        self,
        frames_dir: str | Path,
        promotion_threshold: int = 3,
        zombie_ttl_days: int = 30,
    ):
        self._frames_dir = Path(frames_dir)
        self._frames_dir.mkdir(parents=True, exist_ok=True)
        self._promotion_threshold = promotion_threshold
        self._zombie_ttl_seconds = zombie_ttl_days * 86400

        self._lock = threading.RLock()
        self._queue: queue.Queue = queue.Queue()
        self._stop_event = threading.Event()

        # 内存三索引：主索引 + LU 倒排索引 + 反向关系入边索引
        self._frame_store: Dict[str, dict] = {}
        self._lu_index: Dict[str, List[str]] = {}
        # target_frame -> [{"relation_type": "Is Inherited by", "source_frame": "SubFrame"}]
        self._reverse_rel_index: Dict[str, List[Dict[str, str]]] = {}


        # 阶段 0：启动全量加载并执行僵尸清理
        self._load_and_prune_all()

        self._worker = threading.Thread(
            target=self._background_writer, name="FrameAsyncWriter", daemon=True
        )
        self._worker.start()

    # =========================================================================
    # 1. 只读内存索引查询 (O(1) 零磁盘 I/O)
    # =========================================================================
    def get_frame_dict(self, frame_name: str) -> Optional[dict]:
        with self._lock:
            meta = self._frame_store.get(frame_name)
            return dict(meta) if meta else None

    def get_candidate_frames(self, canonical_lu: str) -> List[str]:
        with self._lock:
            return list(self._lu_index.get(canonical_lu, []))

    def list_all_frame_names(self) -> List[str]:
        with self._lock:
            return list(self._frame_store.keys())

    def get_incoming_relations(self, frame_name: str) -> List[Dict[str, str]]:
        """O(1) 查询内存反向镜像入边（例如某父帧被哪些子帧继承/前置）"""
        with self._lock:
            return [dict(item) for item in self._reverse_rel_index.get(frame_name, [])]

    def _register_reverse_relations(self, source_frame: str, relations: List[dict]) -> None:
        """根据主动正向边自动在内存中推导并注册反向镜像边"""
        for rel in relations:
            rel_type = rel.get("relation_type", "")
            target_frame = rel.get("target_frame", "")
            if not target_frame or target_frame == source_frame:
                continue

            rev_label = REVERSE_RELATION_LABELS.get(rel_type)
            if not rev_label:
                continue

            incoming_list = self._reverse_rel_index.setdefault(target_frame, [])
            entry = {"relation_type": rev_label, "source_frame": source_frame}
            if entry not in incoming_list:
                incoming_list.append(entry)

    # =========================================================================
    # 2. 同步热更新接口（分支 B/C 建帧 & 阶段 3 绑定新词元）
    # =========================================================================
    def save_new_frame_dict(self, frame_data: dict) -> None:
        """分支 B / C：立即落盘新帧并同步刷新内存三索引"""
        frame_name = frame_data["frame_name"]
        now = time.time()
        frame_data.setdefault("status", "auto_learned")
        frame_data.setdefault("hit_count", 1)
        frame_data.setdefault("last_seen_at", now)
        frame_data.setdefault("lex_units", [])

        with self._lock:
            self._frame_store[frame_name] = frame_data
            for lu in frame_data["lex_units"]:
                self._add_lu_mapping(lu, frame_name)
            # 移出 for lu 循环，保证无论 lex_units 是否为空都精准注册一次
            self._register_reverse_relations(frame_name, frame_data.get("relations", []))
            self._atomic_write(self._frames_dir / f"{frame_name}.json", frame_data)


    def bind_lu_to_frame(self, frame_name: str, canonical_lu: str) -> None:
        """阶段 3：原子追加新词元至目标帧 lex_units 并刷新内存倒排索引"""
        with self._lock:
            frame_data = self._frame_store.get(frame_name)
            if not frame_data:
                raise KeyError(f"Frame '{frame_name}' not found in repository.")
            if canonical_lu not in frame_data["lex_units"]:
                frame_data["lex_units"].append(canonical_lu)
                self._add_lu_mapping(canonical_lu, frame_name)
                self._atomic_write(self._frames_dir / f"{frame_name}.json", frame_data)

    # =========================================================================
    # 3. 异步计数与状态晋升队列
    # =========================================================================
    def enqueue_hit(self, frame_name: str) -> None:
        if not self._stop_event.is_set():
            self._queue.put(("HIT", frame_name))

    def flush(self) -> None:
        self._queue.join()

    def _background_writer(self) -> None:
        while not self._stop_event.is_set():
            try:
                action, frame_name = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue

            try:
                if action == "HIT":
                    with self._lock:
                        frame_data = self._frame_store.get(frame_name)
                        if frame_data:
                            frame_data["hit_count"] = frame_data.get("hit_count", 1) + 1
                            frame_data["last_seen_at"] = time.time()
                            if (
                                frame_data.get("status") == "auto_learned"
                                and frame_data["hit_count"] >= self._promotion_threshold
                            ):
                                frame_data["status"] = "verified"
                            self._atomic_write(
                                self._frames_dir / f"{frame_name}.json", frame_data
                            )
            finally:
                self._queue.task_done()

    # =========================================================================
    # 4. 内部初始化与索引维护
    # =========================================================================
    def _load_and_prune_all(self) -> None:
        now = time.time()
        with self._lock:
            self._frame_store.clear()
            self._lu_index.clear()
            self._reverse_rel_index.clear()  # 补充清空反向关系索引

            for file_path in self._frames_dir.glob("*.json"):
                content = file_path.read_text(encoding="utf-8").strip()
                if not content:
                    continue
                data = json.loads(content)
                status = data.get("status", "verified")
                if status == "deprecated":
                    continue

                last_seen = data.get("last_seen_at", now)
                if status == "auto_learned" and (now - last_seen) > self._zombie_ttl_seconds:
                    data["status"] = "deprecated"
                    self._atomic_write(file_path, data)
                    continue

                frame_name = data["frame_name"]
                self._frame_store[frame_name] = data
                for lu in data.get("lex_units", []):
                    self._add_lu_mapping(lu, frame_name)
                # 移出 for lu 循环
                self._register_reverse_relations(frame_name, data.get("relations", []))

    def _add_lu_mapping(self, lu: str, frame_name: str) -> None:
        frames = self._lu_index.setdefault(lu, [])
        if frame_name not in frames:
            frames.append(frame_name)

    @staticmethod
    def _atomic_write(path: Path, data: dict) -> None:
        tmp_path = path.with_suffix(".tmp")
        tmp_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        tmp_path.replace(path)
