"""场景层文件 I/O：frames/<frame_name>.json 与写前快照 snap_{tx_seq}。"""
import shutil
from typing import Iterable

from .json_io import read_json, write_json_atomic
from .layout import VaultLayout
from ..schemas.frame import FrameDefinition
from ..schemas.instance import InstanceRecord


class FrameStore:
    def __init__(self, layout: VaultLayout):
        self._layout = layout

    def read(self, frame_name: str) -> FrameDefinition | None:
        data = read_json(self._layout.frame(frame_name))
        return FrameDefinition.from_dict(data) if data else None

    def require(self, frame_name: str) -> FrameDefinition:
        frame = self.read(frame_name)
        if frame is None:
            raise KeyError(f"框架不存在: {frame_name}")
        return frame

    def read_all(self) -> dict[str, FrameDefinition]:
        return {name: self.require(name) for name in self._layout.frame_names()}

    def write(self, frame: FrameDefinition) -> None:
        write_json_atomic(self._layout.frame(frame.frame_name), frame.to_dict())

    def delete(self, frame_name: str) -> None:
        self._layout.frame(frame_name).unlink(missing_ok=True)

    def write_snapshot(self, frame: FrameDefinition, records: Iterable[tuple[str, InstanceRecord]], tx_seq: int):
        """Copy-on-Write 快照：框架 JSON + 受影响实例记录的完整副本。"""
        payload = {
            "tx_seq": tx_seq,
            "frame": frame.to_dict(),
            "records": [
                {"source_info_id": sid, "record": record.to_dict()} for sid, record in records
            ],
        }
        write_json_atomic(self._layout.snapshot(frame.frame_name, tx_seq), payload)

    def read_snapshot(self, frame_name: str, tx_seq: int):
        data = read_json(self._layout.snapshot(frame_name, tx_seq))
        if not data:
            return None
        records = [(item["source_info_id"], InstanceRecord.from_dict(item["record"])) for item in data["records"]]
        return FrameDefinition.from_dict(data["frame"]), records

    def move_to_trash(self, frame_name: str, tx_seq: int) -> None:
        target = self._layout.trash_dir(tx_seq) / f"{frame_name}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(self._layout.frame(frame_name)), str(target))
