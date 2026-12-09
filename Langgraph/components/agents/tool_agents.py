# /components/agents/tool_agents.py
from __future__ import annotations

import platform
from abc import ABC
from pathlib import Path
from typing import Any, AsyncIterator, List, Optional, Sequence

from components.agents.registry import AgentPluginCatalog
from infra import DeepAgentWorkerRunner, DeepWorkerSpec, log_execution
from infra.registry_exception_mapper import RegistryExceptionMapper
from protocols import AgentProtocol
from protocols.integration import SkillCatalogProtocol, ToolRegistryProtocol
from schemas import AgentResponse, AgentStep, AgentToken, RouteContext, RouteDecision


class BaseDeepToolAgent(AgentProtocol, ABC):
    """
    基于 DeepAgentWorkerRunner 的纯原子工具执行器通用基类（一代理一原子步，完成即退场）：
    1. 统一适配平台 AgentProtocol（run / stream）与 RouteContext -> AgentResponse 契约；
    2. 专注单步原子执行（读取引用水合 -> 执行工具 -> 直写轨道一或目标文件 -> 立即退场）。
    """

    def __init__(
        self,
        runner: DeepAgentWorkerRunner,
        workspace_root: Optional[str] = None,
    ) -> None:
        self._runner = runner
        self._resolved_workspace: Optional[str] = (
            str(Path(workspace_root).resolve())
            if workspace_root and str(workspace_root).strip()
            else None
        )

    def _extra_system_blocks(self, context: RouteContext) -> List[str]:
        _ = context
        return []

    def _build_runtime_blocks(self, context: RouteContext) -> Sequence[str]:
        sys_name = platform.system()
        win_hint = (
            "（Windows 环境严禁使用 `ls`、`find`、`wc`、`sed`、`rm -rf` 或 `<<EOF` 语法）"
            if sys_name == "Windows"
            else ""
        )
        runtime_line = (
            f"【运行环境】当前操作系统为 {sys_name}{win_hint}，请严格遵循 AGENTS.md 中的虚拟路径与并发调用规范。"
        )
        return [runtime_line, *self._extra_system_blocks(context)]

    @log_execution("BaseDeepToolAgent.run")
    async def run(self, context: RouteContext, decision: RouteDecision) -> AgentResponse:
        _ = decision
        return await self._runner.run(
            context,
            extra_system_blocks=self._build_runtime_blocks(context),
        )

    async def stream(
        self, context: RouteContext, decision: RouteDecision
    ) -> AsyncIterator[AgentStep | AgentToken | AgentResponse]:
        resp = await self.run(context, decision)
        for step in resp.steps:
            yield step
        if resp.final_answer:
            yield AgentToken(content=resp.final_answer)
        yield resp


@AgentPluginCatalog.register_plugin(
    agent_id="local_sandbox_agent",
    description="本地工作区原子工具执行器：负责目录扫描、源码检索、文件读写编辑、Git 查询与受控命令执行",
    plannable=True,
    default_llm_role="executor",
)
class LocalSandboxAgent(BaseDeepToolAgent):
    """纯单步原子工作区执行器（受限轮次 <= 8，完成即退场，长产物直写轨道一 WorkingMemoryEngine）"""

    _sandbox_prompt = (
        "你是一个高速、严谨的本地工作区原子工具执行专家（Ephemeral Atomic Worker）。\n"
        "你采用“单步执行、完成即退场”模式，执行预算上限为 8 轮，请严格遵守：\n"
        "- 【引用水合优先】若指令中包含 `[MemoryRef: info_xxx]` 输入句柄，首轮立即调用 `memory__read_refs` 加载 100% 无损原文，严禁重复扫描原文件；\n"
        "- 【并发工具调用】读取或写入多个文件时，必须在同一轮响应中并发发起多个 `read_file` / `write_file` / `edit_file` / `grep` 调用；\n"
        "- 【精准搜索】调用 `grep` 时必须指定具体子目录 `path`（如 `/sources/infra`），严禁扫描根目录 `/`；\n"
        "- 【轨道一外置与早退交卷】若本步产出大段探索分析或结构化切片，请调用 `memory__store_note` 直写轨道一工作记忆体获取 `MemoryRef` 句柄；一旦目标达成即可随时结束输出精炼结论退场，无需凑满轮次。"
    )

    def __init__(
        self,
        llm_client: Any,
        tool_registry: Optional[ToolRegistryProtocol] = None,
        skill_catalog: Optional[SkillCatalogProtocol] = None,
        exception_mapper: Optional[RegistryExceptionMapper] = None,
        workspace_root: Optional[str] = None,
        max_rounds: int = 8,
    ) -> None:
        effective_rounds = max(1, min(max_rounds, 8))
        runner = DeepAgentWorkerRunner(
            spec=DeepWorkerSpec(
                worker_name=self.agent_id,
                system_prompt=self._sandbox_prompt,
                backend_profile="local_sandbox",
                workspace_root=workspace_root,
                enable_shell=True,
                internal_subagents=(),
                max_rounds=effective_rounds,
                recursion_limit=80,
            ),
            llm_client=llm_client,
            tool_registry=tool_registry,
            skill_catalog=skill_catalog,
            exception_mapper=exception_mapper,
        )
        super().__init__(runner=runner, workspace_root=workspace_root)

    @property
    def agent_id(self) -> str:
        return "local_sandbox_agent"


@AgentPluginCatalog.register_plugin(
    agent_id="mcp_tool_agent",
    description="外部 MCP 服务原子执行器：负责调用外部平台 API 与远程工具网关",
    plannable=True,
    default_llm_role="executor",
)
class McpToolAgent(BaseDeepToolAgent):
    """纯单步原子外部 MCP 服务调用器（ephemeral 纯内存后端，完成即退场）"""

    _mcp_prompt = (
        "你是一个外部平台服务原子执行器（Ephemeral MCP Worker）。\n"
        "请主动调用已连接的外部 MCP 工具获取实时数据或触发远程操作，"
        "长结果调用 `memory__store_note` 存入轨道一后，提炼结构化事实与 `MemoryRef` 立即交卷退场。"
    )

    def __init__(
        self,
        llm_client: Any,
        tool_registry: Optional[ToolRegistryProtocol] = None,
        exception_mapper: Optional[RegistryExceptionMapper] = None,
        max_rounds: int = 8,
    ) -> None:
        effective_rounds = max(1, min(max_rounds, 8))
        runner = DeepAgentWorkerRunner(
            spec=DeepWorkerSpec(
                worker_name=self.agent_id,
                system_prompt=self._mcp_prompt,
                backend_profile="ephemeral",
                enable_shell=False,
                internal_subagents=(),
                max_rounds=effective_rounds,
                recursion_limit=64,
            ),
            llm_client=llm_client,
            tool_registry=tool_registry,
            exception_mapper=exception_mapper,
        )
        super().__init__(runner=runner)

    @property
    def agent_id(self) -> str:
        return "mcp_tool_agent"
