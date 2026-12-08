# /infra/llm/strategies/input_sanitizers.py
from __future__ import annotations

from typing import Any

from langchain_core.messages import BaseMessage

from infra.llm.protocols import InputSanitizerProtocol


def _clean_str(text: str) -> str:
    return text.encode("utf-8", errors="replace").decode("utf-8").replace("\x00", "")


class Utf8ControlCharSanitizer(InputSanitizerProtocol):
    """输入前置插件：过滤孤立 UTF-16 代理字符与空字节，防止网关 JSON 解析报 400"""

    def sanitize(self, messages: Any) -> Any:
        if not isinstance(messages, (list, tuple)):
            return messages
        cleaned, changed = [], False
        for msg in messages:
            if isinstance(msg, BaseMessage) and isinstance(msg.content, str):
                safe = _clean_str(msg.content)
                if safe != msg.content:
                    msg, changed = msg.model_copy(update={"content": safe}), True
            elif isinstance(msg, dict) and isinstance(msg.get("content"), str):
                safe = _clean_str(msg["content"])
                if safe != msg["content"]:
                    msg, changed = {**msg, "content": safe}, True
            cleaned.append(msg)
        return cleaned if changed else messages
