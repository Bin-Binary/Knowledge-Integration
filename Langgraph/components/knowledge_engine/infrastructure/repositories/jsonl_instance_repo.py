import json
import threading
from pathlib import Path
from typing import Dict, Optional, List


class JsonlInstanceRepository:
    """
    实例图谱层仓储（零领域模型耦合，按 frame_name 分桶 Append-Only 落盘）
    - 持久化路径: instances_dir/{frame_name}.jsonl
    """

    def __init__(self, instances_dir: str | Path):
        self._instances_dir = Path(instances_dir)
        self._instances_dir.mkdir(parents=True, exist_ok=True)
        self._global_lock = threading.Lock()
        self._file_locks: Dict[str, threading.Lock] = {}

    def append_dict(self, record_data: dict) -> None:
        frame_name = record_data.get("frame_name")
        if not frame_name:
            raise ValueError("Instance record must contain 'frame_name' for bucket routing.")

        file_lock = self._get_file_lock(frame_name)
        target_file = self._instances_dir / f"{frame_name}.jsonl"
        line = json.dumps(record_data, ensure_ascii=False) + "\n"

        with file_lock:
            with target_file.open("a", encoding="utf-8") as f:
                f.write(line)

    def _get_file_lock(self, frame_name: str) -> threading.Lock:
        with self._global_lock:
            if frame_name not in self._file_locks:
                self._file_locks[frame_name] = threading.Lock()
            return self._file_locks[frame_name]

    def query_by_frame_dicts(
        self,
        frame_name: str,
        entity_filter: Optional[str] = None,
        limit: int = 10,
    ) -> List[dict]:
        """按框架名读取历史实例（倒序返回最近 limit 条），支持按标准实体名过滤"""
        target_file = self._instances_dir / f"{frame_name}.jsonl"
        if not target_file.is_file():
            return []

        lock = self._get_file_lock(frame_name)
        with lock:
            lines = target_file.read_text(encoding="utf-8").splitlines()

        matched: List[dict] = []
        # 从文件末尾倒序扫描，优先返回最新沉淀的事实实例
        for line in reversed(lines):
            stripped = line.strip()
            if not stripped:
                continue
            record = json.loads(stripped)
            if entity_filter:
                roles = record.get("roles", {})
                has_entity = any(
                    isinstance(rv, dict) and rv.get("resolved_entity") == entity_filter
                    for rv in roles.values()
                )
                if not has_entity:
                    continue
            matched.append(record)
            if len(matched) >= limit:
                break

        return matched
