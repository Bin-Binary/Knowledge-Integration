from __future__ import annotations

from typing import List, Dict, Optional, Protocol

from .domain.models import FrameObj, InstanceRecord, IncomingFrameRelation


# 定义底层存储的duck-typing预期签名，不import infrastructure具体类，保持完全解耦
class RawFrameStore(Protocol):
    def get_frame_dict(self, frame_name: str) -> Optional[dict]: ...
    def get_candidate_frames(self, canonical_lu: str) -> List[str]: ...
    def list_all_frame_names(self) -> List[str]: ...
    def save_new_frame_dict(self, frame_data: dict) -> None: ...
    def bind_lu_to_frame(self, frame_name: str, canonical_lu: str) -> None: ...
    def enqueue_hit(self, frame_name: str) -> None: ...
    def get_incoming_relations(self, frame_name: str) -> List[Dict[str, str]]: ...


class RawInstanceStore(Protocol):
    def append_dict(self, record_data: dict) -> None: ...
    def query_by_frame_dicts(
        self,
        frame_name: str,
        entity_filter: Optional[str] = None,
        limit: int = 10,
    ) -> List[dict]: ...

class FrameRepositoryAdapter:
    """将纯 dict 进出的底层 Frame 存储适配为强类型 FrameRepository 协议"""

    def __init__(self, raw_store: RawFrameStore) -> None:
        self._store = raw_store

    def get_frame(self, frame_name: str) -> Optional[FrameObj]:
        data = self._store.get_frame_dict(frame_name)
        return FrameObj.model_validate(data) if data else None

    def get_candidate_frames(self, canonical_lu: str) -> List[str]:
        return self._store.get_candidate_frames(canonical_lu)

    def list_all_frame_names(self) -> List[str]:
        return self._store.list_all_frame_names()

    def save_new_frame(self, frame: FrameObj) -> None:
        self._store.save_new_frame_dict(frame.model_dump(mode="json"))

    def bind_lu_to_frame(self, frame_name: str, canonical_lu: str) -> None:
        self._store.bind_lu_to_frame(frame_name, canonical_lu)

    def enqueue_hit(self, frame_name: str) -> None:
        self._store.enqueue_hit(frame_name)

    def get_incoming_relations(self, frame_name: str) -> List[IncomingFrameRelation]:
        raw_list = self._store.get_incoming_relations(frame_name)
        return [IncomingFrameRelation.model_validate(item) for item in raw_list]        


class InstanceRepositoryAdapter:
    """将纯 dict 进出的底层 Instance 存储适配为强类型 InstanceWriter 与 InstanceReader 协议"""

    def __init__(self, raw_store: RawInstanceStore) -> None:
        self._store = raw_store

    def append(self, record: InstanceRecord) -> None:
        self._store.append_dict(record.model_dump(mode="json"))

    def query_by_frame(
        self,
        frame_name: str,
        entity_filter: Optional[str] = None,
        limit: int = 10,
    ) -> List[InstanceRecord]:
        raw_list = self._store.query_by_frame_dicts(
            frame_name=frame_name,
            entity_filter=entity_filter,
            limit=limit,
        )
        return [InstanceRecord.model_validate(item) for item in raw_list]
