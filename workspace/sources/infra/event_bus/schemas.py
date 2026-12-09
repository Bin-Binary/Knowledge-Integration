# /infra/event_bus/schemas.py
from __future__ import annotations

import time
import uuid
from typing import Any, Dict, Optional

from pydantic import BaseModel, ConfigDict, Field


class BaseBusEvent(BaseModel):
    """异步事件总线统一事件基类（强制 Pass-by-Reference 轻量化载荷）"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    event_id: str = Field(default_factory=lambda: f"evt_{uuid.uuid4().hex[:12]}")
    session_id: str = Field(default="default_session", description="关联会话 ID")
    plan_version: int = Field(default=1, ge=0, description="单调递增规划版本号，用于隔离过期事件")
    timestamp: float = Field(default_factory=time.time)
    metadata: Dict[str, Any] = Field(default_factory=dict)

    @property
    def event_name(self) -> str:
        return self.__class__.__name__

    def payload_bytes(self) -> int:
        """估算序列化字节数，供总线护栏校验"""
        return len(self.model_dump_json().encode("utf-8"))
