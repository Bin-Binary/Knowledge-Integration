"""实例层批次 I/O：instances/<source_info_id>.jsonl，一行一条记录，整体原子换入。"""
from typing import Iterator

from .json_io import read_json, read_jsonl, write_json_atomic, write_jsonl_atomic
from .layout import VaultLayout
from ..schemas.codec import from_jsonable, to_jsonable
from ..schemas.instance import InstanceRecord, SourceMeta


class BatchStore:
    def __init__(self, layout: VaultLayout):
        self._layout = layout

    def read(self, source_info_id: str) -> list[InstanceRecord]:
        path = self._layout.batch(source_info_id)
        return [InstanceRecord.from_dict(row) for row in read_jsonl(path)]

    def write(self, source_info_id: str, records) -> None:
        ordered = sorted(records, key=lambda r: (r.line_no, r.sent_idx, r.anno_id))
        write_jsonl_atomic(self._layout.batch(source_info_id), [r.to_dict() for r in ordered])

    def exists(self, source_info_id: str) -> bool:
        return self._layout.batch(source_info_id).exists()

    def delete(self, source_info_id: str) -> None:
        for path in (self._layout.batch(source_info_id), self._layout.source_meta(source_info_id)):
            path.unlink(missing_ok=True)

    def read_meta(self, source_info_id: str) -> SourceMeta | None:
        data = read_json(self._layout.source_meta(source_info_id))
        return from_jsonable(SourceMeta, data) if data else None

    def write_meta(self, meta: SourceMeta) -> None:
        write_json_atomic(self._layout.source_meta(meta.source_info_id), to_jsonable(meta))

    def iter_all(self) -> Iterator[tuple[str, InstanceRecord]]:
        for source_info_id in self._layout.batch_ids():
            for record in self.read(source_info_id):
                yield source_info_id, record

    def find(self, source_info_id: str, anno_id: str) -> InstanceRecord | None:
        for record in self.read(source_info_id):
            if record.anno_id == anno_id:
                return record
        return None
