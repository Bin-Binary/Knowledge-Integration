# /infra/checkpoint/deferred.py
"""延迟绑定检查点代理（D3 的依赖倒置实现）。

LangGraph 在 compile 时就捕获 checkpointer 引用，而 AsyncSqliteSaver 的连接必须由
FastAPI lifespan 打开/关闭。本代理把"图已持有引用"与"连接尚未就绪"解耦：
- compile 阶段注入代理本身（稳定句柄）；
- lifespan 启动时 bind 真实 saver，关闭时 unbind；
- 运行期所有读写全部转发到真实 saver，图无需重新编译。
"""
from __future__ import annotations

import logging
from typing import Any, Optional

from langgraph.checkpoint.base import BaseCheckpointSaver

logger = logging.getLogger(__name__)


class DeferredCheckpointSaver(BaseCheckpointSaver[Any]):
    """可绑定/解绑的检查点代理：未绑定即报错，避免静默退化为无持久化"""

    def __init__(self) -> None:
        super().__init__()
        self._bound: Optional[BaseCheckpointSaver[Any]] = None

    @property
    def is_bound(self) -> bool:
        return self._bound is not None

    def bind(self, saver: BaseCheckpointSaver[Any]) -> None:
        self._bound = saver
        logger.info("[Checkpoint] 已绑定后端: %s", type(saver).__name__)

    def unbind(self) -> None:
        if self._bound is not None:
            logger.info("[Checkpoint] 已解绑后端: %s", type(self._bound).__name__)
        self._bound = None

    def _require(self) -> BaseCheckpointSaver[Any]:
        if self._bound is None:
            raise RuntimeError(
                "检查点后端尚未绑定：请通过 lifespan 打开后端后再处理请求"
                "（execution_budget.checkpoint.backend 配置项）。"
            )
        return self._bound

    def get_tuple(self, config: Any) -> Any:
        return self._require().get_tuple(config)

    def list(self, config: Any, *args: Any, **kwargs: Any) -> Any:
        return self._require().list(config, *args, **kwargs)

    def put(self, config: Any, checkpoint: Any, metadata: Any, new_versions: Any) -> Any:
        return self._require().put(config, checkpoint, metadata, new_versions)

    def put_writes(self, config: Any, writes: Any, task_id: Any, task_path: str = "") -> Any:
        return self._require().put_writes(config, writes, task_id, task_path)

    def delete_thread(self, thread_id: str) -> None:
        return self._require().delete_thread(thread_id)

    async def aget_tuple(self, config: Any) -> Any:
        return await self._require().aget_tuple(config)

    async def alist(self, config: Any, *args: Any, **kwargs: Any) -> Any:
        return await self._require().alist(config, *args, **kwargs)

    async def aput(self, config: Any, checkpoint: Any, metadata: Any, new_versions: Any) -> Any:
        return await self._require().aput(config, checkpoint, metadata, new_versions)

    async def aput_writes(self, config: Any, writes: Any, task_id: Any, task_path: str = "") -> Any:
        return await self._require().aput_writes(config, writes, task_id, task_path)

    async def adelete_thread(self, thread_id: str) -> None:
        return await self._require().adelete_thread(thread_id)


__all__ = ["DeferredCheckpointSaver"]
