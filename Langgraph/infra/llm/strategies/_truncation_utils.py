# /infra/llm/strategies/_truncation_utils.py
from __future__ import annotations

import copy
from typing import Any, Tuple

from langchain_core.messages import BaseMessage, HumanMessage
from openai import BadRequestError

from infra.exceptions import StructuredOutputError

TRUNCATION_MARKERS: Tuple[str, ...] = (
    "Unterminated string",
    "Expecting value",
    "Invalid JSON",
    "JSONDecodeError",
    "EOF while parsing",
    "length",
)


def is_truncation_error(err: BaseException) -> bool:
    """统一识别由 max_tokens 截断引发的网关 400 或结构化解析异常"""
    if isinstance(err, StructuredOutputError) and err.metadata.get("finish_reason") == "length":
        return True

    err_str = str(err)
    target = err.__cause__ if err.__cause__ is not None else err
    is_400 = (
        isinstance(target, BadRequestError)
        or getattr(target, "status_code", None) == 400
        or "Error code: 400" in err_str
    )
    return (is_400 or isinstance(err, StructuredOutputError)) and any(
        m in err_str for m in TRUNCATION_MARKERS
    )


def append_instruction_to_messages(messages: Any, instruction: str) -> Any:
    """无副作用地向消息列表尾部追加指令（兼容 BaseMessage、dict 与 PromptValue）"""
    if hasattr(messages, "to_messages"):
        messages = messages.to_messages()

    if not isinstance(messages, list):
        return messages

    cloned = copy.deepcopy(messages)
    if cloned and isinstance(cloned[-1], BaseMessage):
        last = cloned[-1]
        cloned[-1] = last.model_copy(update={"content": f"{last.content}\n\n{instruction}"})
    elif cloned and isinstance(cloned[-1], dict):
        cloned[-1]["content"] = f"{cloned[-1].get('content', '')}\n\n{instruction}"
    else:
        cloned.append(HumanMessage(content=instruction))
    return cloned
