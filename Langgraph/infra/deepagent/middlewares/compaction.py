# infra/deepagent/middlewares/compaction.py
"""消息降维纯算子：无中间件状态、无 ContextVar，仅做确定性消息体积压缩与印记提取。"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Sequence, Tuple

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

BASELINE_SNAPSHOT_PREFIX = "[控制环基线快照]"

WRITE_TOOL_NAMES: Tuple[str, ...] = ("write_file", "edit_file")
READ_TOOL_NAME = "read_file"
REFLECT_TOOL_NAME = "think__reflect_and_plan"

READ_FILES_KEEP = 15
RECENT_NOTES_KEEP = 3
NOTE_PREVIEW_CHARS = 200
ARG_SUMMARY_CHARS = 120
TOOL_OUTPUT_PREVIEW_CHARS = 200


def _content_text(msg: BaseMessage) -> str:
    content = getattr(msg, "content", "")
    if isinstance(content, str):
        return content
    return str(content)


def estimate_message_bytes(msg: BaseMessage) -> int:
    """估算单条消息的 UTF-8 字节数（含 AIMessage.tool_calls 的大参数）"""
    total = len(_content_text(msg).encode("utf-8"))
    if isinstance(msg, AIMessage):
        for tool_call in getattr(msg, "tool_calls", None) or []:
            total += len(json.dumps(tool_call, ensure_ascii=False).encode("utf-8"))
    return total


def partition_messages_safely(
    msg_list: Sequence[BaseMessage],
    keep_recent: int,
) -> Tuple[List[BaseMessage], List[BaseMessage], List[BaseMessage]]:
    """三段式安全切分：head 到首条 HumanMessage（含），middle 可压缩，tail 原样保留。

    原子边界对齐：若切点落在 ToolMessage 上则向前回溯到发起该调用的 AIMessage，
    绝不拆散 AIMessage(tool_calls) 与 ToolMessage(tool_call_id) 的配对。
    """
    messages = list(msg_list)
    if not messages:
        return [], [], []

    head_end = 0
    for idx, msg in enumerate(messages):
        head_end = idx + 1
        if isinstance(msg, HumanMessage):
            break

    cut_idx = len(messages) - max(0, int(keep_recent))
    while cut_idx > head_end and cut_idx < len(messages) and isinstance(
        messages[cut_idx], ToolMessage
    ):
        cut_idx -= 1

    if cut_idx <= head_end:
        return messages[:head_end], [], messages[head_end:]

    return messages[:head_end], messages[head_end:cut_idx], messages[cut_idx:]


def compact_ai_tool_calls(msg: AIMessage, threshold: int) -> AIMessage:
    """折叠 AIMessage 中超出阈值的字符串参数（保留 path / file_path 等短字段）"""
    tool_calls = getattr(msg, "tool_calls", None) or []
    if not tool_calls:
        return msg

    folded = False
    new_tool_calls: List[Dict[str, Any]] = []
    for tool_call in tool_calls:
        args = tool_call.get("args")
        if not isinstance(args, dict):
            new_tool_calls.append(tool_call)
            continue
        new_args: Dict[str, Any] = {}
        for key, value in args.items():
            if isinstance(value, str) and len(value) > threshold:
                preview = value[:ARG_SUMMARY_CHARS].replace(chr(10), " ")
                new_args[key] = (
                    f"[历史参数已折叠 | 原长 {len(value)} 字符 | 摘要: {preview}...]"
                )
                folded = True
            else:
                new_args[key] = value
        new_tool_calls.append({**tool_call, "args": new_args})

    if not folded:
        return msg
    return msg.model_copy(update={"tool_calls": new_tool_calls})


def _fold_tool_message(msg: ToolMessage, threshold: int) -> BaseMessage:
    text = _content_text(msg)
    if len(text) <= threshold:
        return msg
    preview = text[:TOOL_OUTPUT_PREVIEW_CHARS].replace("\n", " ").strip()
    return ToolMessage(
        content=(
            f"[历史工具输出已折叠 | 原长 {len(text)} 字符 | "
            f"摘要: {preview}...（如需核对细节可重新读取）]"
        ),
        tool_call_id=msg.tool_call_id,
        name=getattr(msg, "name", None),
    )


def compact_tool_messages(
    messages: Sequence[BaseMessage],
    *,
    keep_recent: int = 12,
    tool_msg_threshold: int = 500,
) -> List[BaseMessage]:
    """对 middle 区段做基础降维：超长工具输出折叠 + 超长工具调用参数折叠"""
    msg_list = list(messages)
    if len(msg_list) <= keep_recent + 2:
        return msg_list

    head, middle, tail = partition_messages_safely(msg_list, keep_recent)
    if not middle:
        return msg_list

    compacted_middle: List[BaseMessage] = []
    for msg in middle:
        if isinstance(msg, ToolMessage):
            compacted_middle.append(_fold_tool_message(msg, tool_msg_threshold))
        elif isinstance(msg, AIMessage):
            compacted_middle.append(compact_ai_tool_calls(msg, tool_msg_threshold))
        else:
            compacted_middle.append(msg)

    return [*head, *compacted_middle, *tail]


def _pick_path(args: Dict[str, Any]) -> str:
    raw = args.get("path") or args.get("file_path")
    return str(raw) if raw else ""


def _pick_note(args: Dict[str, Any]) -> str:
    raw = args.get("plan") or args.get("reflection") or args.get("thought")
    if raw is None:
        raw = args.get("content")
    return str(raw)[:NOTE_PREVIEW_CHARS] if raw else ""


def extract_imprint_from_messages(messages: Sequence[BaseMessage]) -> Dict[str, Any]:
    """从待压缩区段的工具调用中提取可安全留存的结构化印记"""
    written_files: List[str] = []
    read_files: List[str] = []
    recent_notes: List[str] = []

    for msg in messages:
        if not isinstance(msg, AIMessage):
            continue
        for tool_call in getattr(msg, "tool_calls", None) or []:
            name = str(tool_call.get("name", ""))
            args = tool_call.get("args")
            if not isinstance(args, dict):
                continue
            if name in WRITE_TOOL_NAMES:
                path = _pick_path(args)
                if path:
                    written_files.append(path)
            elif name == READ_TOOL_NAME:
                path = _pick_path(args)
                if path:
                    read_files.append(path)
            elif name == REFLECT_TOOL_NAME:
                note = _pick_note(args)
                if note:
                    recent_notes.append(note)

    return {
        "claimed_written_files": list(dict.fromkeys(written_files)),
        "read_files": read_files[-READ_FILES_KEEP:],
        "recent_notes": recent_notes[-RECENT_NOTES_KEEP:],
    }


def sanitize_tool_call_pairs(messages: Sequence[BaseMessage]) -> List[BaseMessage]:
    """剔除无应答的 tool_calls 与孤立 ToolMessage，保证消息配对结构合法（规划/推理共用）"""
    paired = {m.tool_call_id for m in messages if isinstance(m, ToolMessage)}
    live_ids: set[str] = set()
    kept: List[BaseMessage] = []
    for msg in messages:
        call_ids = {c.get("id") for c in (getattr(msg, "tool_calls", None) or [])}
        if call_ids and not call_ids <= paired:
            continue
        live_ids |= call_ids
        kept.append(msg)
    return [m for m in kept if not isinstance(m, ToolMessage) or m.tool_call_id in live_ids]


__all__ = [
    "BASELINE_SNAPSHOT_PREFIX",
    "compact_ai_tool_calls",
    "compact_tool_messages",
    "estimate_message_bytes",
    "extract_imprint_from_messages",
    "partition_messages_safely",
    "sanitize_tool_call_pairs",
]