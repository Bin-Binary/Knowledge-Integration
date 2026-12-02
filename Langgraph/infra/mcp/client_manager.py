# infra/mcp/client_manager.py
import logging
from typing import Any, List, Optional

from langchain_core.tools import BaseTool

logger = logging.getLogger(__name__)


class McpClientManager:
    """MCP 客户端管理器占位实现：保留生命周期与工具获取接口，不建立任何外部连接"""

    def __init__(self, manifest: Optional[Any] = None) -> None:
        self._manifest = manifest

    async def startup(self) -> None:
        logger.warning("[McpClientManager] 占位实现，未连接任何 MCP 服务")

    async def shutdown(self) -> None:
        logger.warning("[McpClientManager] 占位实现，无需释放 MCP 连接")

    async def get_tools_for_agent(self, agent_name: str) -> List[BaseTool]:
        return []