# infra/deepagent/middlewares/read_cache.py
"""R2 读放大治理：只读工具结果 LRU 缓存 + 落消息前截断 + 同轮并发读排队。

设计约束：
- 纯内存确定性算子，不写磁盘；缓存键携带文件指纹（mtime_ns + size），文件变更即自动失效；
- 中间件实例被多任务并发共享，因此只持有只读配置与 LRU 字典，不挂任务级可变状态；
- 截断发生在工具结果落消息之前，杜绝「先灌满上下文再事后折叠」的缓存前缀改写。
"""
from __future__ import annotations

import asyncio
import logging
from collections import OrderedDict
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, Optional, Tuple

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import ToolMessage
from langgraph.prebuilt.tool_node import ToolCallRequest

from infra.deepagent.middlewares.tool_sanitizer import normalize_to_virtual_path

logger = logging.getLogger(__name__)

CACHEABLE_READ_TOOLS: frozenset[str] = frozenset({"read_file", "glob", "grep"})
CACHE_MAX_ENTRIES = 256
READ_FILE_TRUNCATION_HINT = "\n\n[输出已截断，可调大 offset 续读：offset={offset}]"
GENERIC_TRUNCATION_HINT = "\n\n[输出已截断，请缩小 pattern 或指定更具体的子目录后重试]"

PathFingerprint = Tuple[int, int]


def _fingerprint(resolved: Optional[Path]) -> PathFingerprint:
    """文件指纹 (mtime_ns, size)；无物理路径时返回 (0, 0)，表示只按虚拟路径做键"""
    if resolved is None:
        return 0, 0
    try:
        stat = resolved.stat()
    except OSError:
        return 0, 0
    return stat.st_mtime_ns, stat.st_size


class DeepAgentReadCacheMiddleware(AgentMiddleware):
    """只读工具（read_file / glob / grep）结果缓存与落消息前截断中间件"""

    def __init__(
        self,
        *,
        worker_name: str,
        workspace_root: Optional[str] = None,
        max_read_file_chars: int = 6000,
        max_parallel_reads: int = 4,
        enable_cache: bool = True,
    ) -> None:
        super().__init__()
        self._worker_name = worker_name
        self._workspace_root: Optional[Path] = (
            Path(workspace_root).resolve()
            if workspace_root and str(workspace_root).strip()
            else None
        )
        self._max_chars = max(200, int(max_read_file_chars))
        self._semaphore = asyncio.Semaphore(max(1, int(max_parallel_reads)))
        self._cache_enabled = bool(enable_cache)
        self._cache: "OrderedDict[Tuple[Any, ...], str]" = OrderedDict()

    def _resolve(self, virtual_path: str) -> Optional[Path]:
        """把虚拟路径映射为工作区物理路径；无工作区（ephemeral）时返回 None"""
        if self._workspace_root is None or not virtual_path:
            return None
        normalized = normalize_to_virtual_path(virtual_path, self._workspace_root)
        if not normalized.startswith("/"):
            return None
        return self._workspace_root / normalized.lstrip("/")

    def _cache_key(
        self, tool_name: str, args: Dict[str, Any]
    ) -> Optional[Tuple[Any, ...]]:
        if not self._cache_enabled or tool_name not in CACHEABLE_READ_TOOLS:
            return None
        path = str(args.get("file_path") or args.get("path") or "/")
        key: Tuple[Any, ...] = (tool_name, path, *_fingerprint(self._resolve(path)))
        if tool_name == "read_file":
            key += (int(args.get("offset") or 0), int(args.get("limit") or 0))
        else:
            key += (str(args.get("pattern") or ""), str(args.get("glob") or ""))
        return key

    def _remember(self, key: Tuple[Any, ...], text: str) -> None:
        self._cache[key] = text
        self._cache.move_to_end(key)
        while len(self._cache) > CACHE_MAX_ENTRIES:
            self._cache.popitem(last=False)

    def _truncate(self, tool_name: str, text: str, args: Dict[str, Any]) -> str:
        """超限截断：read_file 给出可续读的 offset，其余只读工具提示收窄检索范围"""
        if len(text) <= self._max_chars:
            return text
        head = text[: self._max_chars]
        if tool_name != "read_file":
            return head + GENERIC_TRUNCATION_HINT
        next_offset = int(args.get("offset") or 0) + head.count("\n")
        return head + READ_FILE_TRUNCATION_HINT.format(offset=next_offset)

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[Any]],
    ) -> Any:
        tool_call = request.tool_call or {}
        tool_name = str(tool_call.get("name") or "")
        if tool_name not in CACHEABLE_READ_TOOLS:
            return await handler(request)
        raw_args = tool_call.get("args")
        args: Dict[str, Any] = raw_args if isinstance(raw_args, dict) else {}

        key = self._cache_key(tool_name, args)
        if key is not None and key in self._cache:
            self._cache.move_to_end(key)
            logger.info(
                "[DeepAgentReadCache:%s] 命中缓存 tool=%s path=%s",
                self._worker_name, tool_name, args.get("file_path") or args.get("path") or "/",
            )
            return ToolMessage(
                content=self._cache[key],
                tool_call_id=str(tool_call.get("id") or ""),
                name=tool_name,
            )

        async with self._semaphore:
            result = await handler(request)

        if not isinstance(result, ToolMessage) or not isinstance(result.content, str):
            return result
        text = result.content
        truncated = self._truncate(tool_name, text, args)
        if key is not None:
            self._remember(key, truncated)
        if truncated == text:
            return result
        logger.info(
            "[DeepAgentReadCache:%s] 落消息前截断 tool=%s path=%s | %d -> %d 字符",
            self._worker_name, tool_name, args.get("file_path") or args.get("path") or "/",
            len(text), len(truncated),
        )
        return result.model_copy(update={"content": truncated})