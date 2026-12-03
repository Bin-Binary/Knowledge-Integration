from typing import List, Optional

from langchain_core.tools import BaseTool

from infra.mcp.client_manager import McpClientManager
from infra.tools.registry import ToolProviderCatalog


@ToolProviderCatalog.register_provider(provider_id="mcp_tools", priority=30)
class McpToolProvider:
    """将外部 MCP 连接池管理器适配为同构的自注册 ToolProvider"""

    def __init__(self, mcp_manager: Optional[McpClientManager] = None) -> None:
        self._mcp_manager = mcp_manager

    async def get_tools_for_agent(self, agent_name: str) -> List[BaseTool]:
        if self._mcp_manager is None:
            return []
        return await self._mcp_manager.get_tools_for_agent(agent_name)
