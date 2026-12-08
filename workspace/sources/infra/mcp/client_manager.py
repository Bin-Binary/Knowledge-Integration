# infra/mcp/client_manager.py
import logging
from typing import Any, Dict, List, Optional, Set

from langchain_core.tools import BaseTool

try:
    from langchain_mcp_adapters.client import MultiServerMCPClient
except ImportError:
    MultiServerMCPClient = None  # type: ignore[assignment,misc]

from infra.exceptions import AgentBusinessError
from schemas.integration import IntegrationManifest, McpServerConfig

logger = logging.getLogger(__name__)


class _McpConnectionError(AgentBusinessError):
    """MCP 服务连接异常"""

    def __init__(self, server_id: str, detail: str) -> None:
        super().__init__(
            message=f"MCP 服务 '{server_id}' 连接异常: {detail}",
            error_code="integration.mcp_connection_error",
            user_friendly_hint="外部工具服务暂时不可用，请稍后重试。",
            metadata={"server_id": server_id, "detail": detail},
        )


class _McpAccessDeniedError(AgentBusinessError):
    """MCP 服务越权访问异常"""

    def __init__(self, agent_name: str, server_id: str) -> None:
        super().__init__(
            message=f"Agent '{agent_name}' 无权访问 MCP 服务 '{server_id}'",
            error_code="integration.mcp_access_denied",
            user_friendly_hint="当前执行节点无权使用该外部工具服务，请联系管理员调整权限配置。",
            metadata={"agent_name": agent_name, "server_id": server_id},
        )


class McpClientManager:
    """
    MCP 客户端连接池管理器（适配 langchain-mcp-adapters >= 0.1.0）：
    1. 支持 stdio / sse / streamable_http 传输协议，透传远程网关 headers 与 timeout；
    2. 遵循 enabled 服务开关，仅初始化已启用的 MCP 服务；
    3. 按 server_id 独立异步拉取工具并存入 _all_tools[server_id]；
    4. 按 mcpBindings 过滤并返回指定 Agent 有权访问的 list[BaseTool]。
    """

    def __init__(self, manifest: IntegrationManifest) -> None:
        self._server_configs: Dict[str, McpServerConfig] = dict(manifest.mcpServers)
        self._global_mcps: Set[str] = set(manifest.mcpBindings.global_mcps)
        self._agent_mcps: Dict[str, Set[str]] = {
            agent: set(servers) for agent, servers in manifest.mcpBindings.agents.items()
        }
        self._client: Optional[MultiServerMCPClient] = None
        self._all_tools: Dict[str, List[BaseTool]] = {}

    def _effective_mcps(self, agent_name: str) -> Set[str]:
        """计算指定 Agent 的有效 MCP 服务集 = global | agents[agent_name]"""
        return self._global_mcps | self._agent_mcps.get(agent_name, set())

    def _build_client_config(self) -> Dict[str, Dict[str, Any]]:
        """将已启用的 McpServerConfig 集合转换为 MultiServerMCPClient 所需的配置字典"""
        config: Dict[str, Dict[str, Any]] = {}
        for server_id, cfg in self._server_configs.items():
            if not getattr(cfg, "enabled", True):
                logger.info("[McpClientManager] MCP 服务 '%s' 已禁用 (enabled=false)，跳过配置", server_id)
                continue

            entry: Dict[str, Any] = {"transport": cfg.transport}
            if cfg.transport == "stdio":
                entry["command"] = cfg.command or ""
                entry["args"] = cfg.args
                if cfg.env:
                    entry["env"] = cfg.env
            else:
                entry["url"] = cfg.url or ""
                if getattr(cfg, "headers", None):
                    entry["headers"] = dict(cfg.headers)
                if getattr(cfg, "timeout", None) is not None:
                    entry["timeout"] = float(cfg.timeout) / 1000.0

            config[server_id] = entry
        return config

    async def startup(self) -> None:
        """初始化 MultiServerMCPClient 并按 server_id 异步拉取各 MCP 服务工具列表"""
        client_config = self._build_client_config()
        if not client_config:
            logger.info("[McpClientManager] 无已启用的 MCP 服务配置，跳过启动")
            return

        if MultiServerMCPClient is None:
            raise ImportError(
                "未安装 'langchain-mcp-adapters'，请先执行 `pip install langchain-mcp-adapters` 后再启用 MCP 服务。"
            )

        try:
            self._client = MultiServerMCPClient(client_config)

            for server_id in client_config:
                try:
                    server_tools = await self._client.get_tools(server_name=server_id)
                    self._all_tools[server_id] = list(server_tools)
                    logger.info(
                        "[McpClientManager] MCP 服务 '%s' 已发现 %d 个工具",
                        server_id,
                        len(self._all_tools[server_id]),
                    )
                except Exception as exc:
                    logger.error(
                        "[McpClientManager] MCP 服务 '%s' 工具拉取失败（已降级跳过，不影响主服务启动）: %s",
                        server_id,
                        exc,
                    )
                    self._all_tools.pop(server_id, None)

            logger.info(
                "[McpClientManager] 启动完成，已发现 %d 个 MCP 服务的工具",
                len(self._all_tools),
            )
        except _McpConnectionError:
            raise
        except Exception as exc:
            logger.error("[McpClientManager] 启动异常: %s", exc)
            await self._cleanup_resources()
            raise _McpConnectionError(
                server_id="__init__", detail=str(exc)
            ) from exc

    async def shutdown(self) -> None:
        """清理所有已缓存的 MCP 客户端与工具状态"""
        await self._cleanup_resources()
        logger.info("[McpClientManager] 已释放所有 MCP 客户端资源")

    async def _cleanup_resources(self) -> None:
        """安全清理所有内部状态"""
        self._client = None
        self._all_tools = {}

    async def get_tools_for_agent(self, agent_name: str) -> List[BaseTool]:
        """按 mcpBindings 权限过滤并返回指定 Agent 有权访问的 MCP Tools"""
        effective_server_ids = self._effective_mcps(agent_name)
        if not effective_server_ids:
            return []

        tools: List[BaseTool] = []
        for server_id in effective_server_ids:
            if server_id not in self._server_configs:
                logger.warning(
                    "[McpClientManager] Agent '%s' 绑定了不存在的 MCP 服务: '%s'",
                    agent_name,
                    server_id,
                )
                continue

            server_tools = self._all_tools.get(server_id, [])
            if not server_tools:
                logger.debug(
                    "[McpClientManager] MCP 服务 '%s' 暂无可用工具",
                    server_id,
                )
            tools.extend(server_tools)

        return tools

    async def get_all_tools_unfiltered(self) -> List[BaseTool]:
        """调试用：返回所有已发现的 MCP 工具（不过滤权限）"""
        all_tools: List[BaseTool] = []
        for tools in self._all_tools.values():
            all_tools.extend(tools)
        return all_tools
