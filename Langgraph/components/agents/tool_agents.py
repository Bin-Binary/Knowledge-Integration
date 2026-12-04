# components/agents/tool_agents.py
from __future__ import annotations

import logging
import platform
from pathlib import Path
from abc import ABC
from typing import Any, AsyncIterator, List, Optional, Sequence

from components.agents.registry import AgentPluginCatalog
from infra import (
    DeepAgentWorkerRunner,
    DeepWorkerSpec,
    log_execution,
)
from infra.registry_exception_mapper import RegistryExceptionMapper
from protocols import AgentProtocol
from protocols.integration import SkillCatalogProtocol, ToolRegistryProtocol
from schemas import (
    AgentResponse,
    AgentStep,
    AgentToken,
    RouteContext,
    RouteDecision,
)

logger = logging.getLogger(__name__)


class BaseDeepToolAgent(AgentProtocol, ABC):
    """
    基于 DeepAgentWorkerRunner 的工具原子执行器通用基类：
    1. 统一适配平台 AgentProtocol（run / stream）与 RouteContext -> AgentResponse 契约；
    2. 自动继承长上下文摘要压缩、大输出自动转存、主备模型容灾与 FailureContext 异常映射；
    3. 保留 _extra_system_blocks() 扩展钩子与运行期 OS 环境提示注入。
    """

    _system_prompt: str = (
        "你是一个专业、严谨的工具执行器。请主动调用已绑定的工具完成任务，"
        "获取真实执行输出后整理清晰、客观的结果摘要返回。"
    )

    def __init__(
        self,
        runner: DeepAgentWorkerRunner,
        workspace_root: Optional[str] = None,
    ) -> None:
        self._runner = runner
        self._resolved_workspace: Optional[str] = (
            str(Path(workspace_root).resolve()) if workspace_root and str(workspace_root).strip() else None
        )

    def _extra_system_blocks(self, context: RouteContext) -> List[str]:
        """子类扩展钩子：按需向单次执行上下文追加动态提示块"""
        _ = context
        return []

    def _build_runtime_blocks(self, context: RouteContext) -> Sequence[str]:
        sys_name = platform.system()
        win_hint = (
            "（Windows 环境严禁使用 `pwd`、`ls`、`mkdir -p`、`rm -rf` 等 Linux 命令；列目录必须用 `ls` 或 `glob` 工具）"
            if sys_name == "Windows"
            else ""
        )
        lines = [
            f"【运行环境】当前操作系统为 {sys_name}{win_hint}，请使用与该系统兼容的路径与命令格式。",
            "【工具选择优先级】存在专用工具（如 `ls`、`glob`、`read_file`、`write_file`、`edit_file`、`builtin__read_multiple_files`、`git__*`）时"
            "必须优先调用专用工具，严禁通过 `execute` 命令行变相读写文件、列目录或执行 Git 操作。",
        ]
        if self._resolved_workspace:
            lines.append(
                f"【授权工作空间（最高优先级，覆盖任何上游示例路径）】\n"
                f"当前唯一授权的工作空间物理根目录为：`{self._resolved_workspace}`（对应虚拟根路径 `/`）。\n"
                "- 调用内置文件工具（`ls`、`glob`、`read_file`、`write_file`、`edit_file`）时，必须使用基于 `/` 的虚拟路径（如 `/temp_repos`，严禁传入 `D:/...`）；\n"
                "- 调用 `execute` 运行外部命令行脚本（如 `node`、`python`）时，使用基于工作空间根目录的普通相对路径（如 `ds-build/code-kb` 或 `skills/using-okl/scripts/okl.mjs`）。"
            )
        return ["\n".join(lines), *self._extra_system_blocks(context)]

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
        """流式适配：逐步吐出工具执行轨迹与最终答复块"""
        resp = await self.run(context, decision)
        for step in resp.steps:
            yield step
        if resp.final_answer:
            yield AgentToken(content=resp.final_answer)
        yield resp


_EXPLORER_SUBAGENT: dict[str, str] = {
    "name": "readonly_explorer",  # 建议用具备“只读调研”语义的名称，并确保与 _sandbox_prompt 中的 subagent_type 完全一致
    "description": (
        "高并发只读调研专家（Subagent）。"
        "擅长批量扫描目录、全文检索、"
        "一次性批量读取多个源码或文档文件以及查询 Git 历史，"
        "并返回高密度结构化技术摘要。"
    ),
    "system_prompt": (
        "你是一个高速、严谨的只读调研专家（Readonly Explorer）。\n"
        "1. 每次收到调研任务时，必须在单轮响应中并发调用多个 `read_file` / `grep` / `glob` 工具，严禁逐个文件串行读取；\n"
        "2. 严格保持只读探索，不修改任何磁盘文件；\n"
        "3. 提炼出精准的文件路径、核心函数/类签名、调用链依赖与关键配置事实后，输出结构化高密度摘要供主控智能体直接落盘；\n"
        "4. 若上游错误派发了创建/写入/修改文件的指令，立即停止写入动作，仅返回调研结论并提示主控智能体自行调用工具落盘。"
    ),
}


@AgentPluginCatalog.register_plugin(
    agent_id="local_sandbox_agent",
    description="本地工作区沙箱执行器：负责目录浏览、文件读写编辑；Git 仓库管理（克隆、分支查询与切换、拉取、历史查询与对比）；受控 Shell 命令执行",
    plannable=True,
    default_llm_role="executor",
)
class LocalSandboxAgent(BaseDeepToolAgent):

    _sandbox_prompt = (
        "你是一个本地工作区与标准化技能执行专家（Local Sandbox & Skill Executor）。\n"
        "请严格在授权的工作区白名单内使用原生工具与增强工具完成操作：\n"
        "- 【技能规程（SOP）优先】若任务匹配了已加载的技能（SKILL.md），必须严格遵循其阶段步骤与关联子技能执行，严禁跳过校验或编造格式；\n"
        "- 【脚本执行规范】执行技能目录内的 `.mjs` / `.py` 等脚本时，直接使用 `execute` 工具按手册命令调用 `node` 或 `python` 运行（工作区相对路径如 `ds-build/code-kb`，禁止照抄手册示例仓库名）；\n"
        "- 【文件与并发调用】单文件与批量读写统一使用原生 `read_file`、`write_file`、`edit_file`；需要读取或写入多个文件时，必须在**同一轮响应中并发发起多个 `read_file` / `write_file` 调用**，严禁每轮只调 1 个文件挤牙膏；\n"
        "- 【多模块并行外包】涉及 2 个及以上独立模块/目录调研时，必须在同一轮响应中并发调用多个 `task(subagent_type=\"readonly_explorer\", ...)` 并行拆解，主智能体负责汇总与最终落盘；\n"
        "- 【Git 专属工具】Git 查询与提交导出优先使用 `git__log`、`git__status_diff` 与 `git__show_batch`；\n"
        "- 【探索未知仓库目录结构】优先使用 `glob(pattern=\"**/*\")` 一次性列出全量文件树，避免逐层多次调用 `ls`；\n"
        "- 【不要重复】已在当前对话上下文中读取过的 `SKILL.md` 规范无需重复读取，直接按规范执行下一步工具调用。"
    )    

    def __init__(
        self,
        llm_client: Any,
        tool_registry: Optional[ToolRegistryProtocol] = None,
        skill_catalog: Optional[SkillCatalogProtocol] = None,
        exception_mapper: Optional[RegistryExceptionMapper] = None,
        workspace_root: Optional[str] = None,
    ) -> None:
        runner = DeepAgentWorkerRunner(
            spec=DeepWorkerSpec(
                worker_name=self.agent_id,
                system_prompt=self._sandbox_prompt,
                backend_profile="local_sandbox",
                workspace_root=workspace_root,
                enable_shell=True,
                internal_subagents=(_EXPLORER_SUBAGENT,),
                recursion_limit=240,  # 兼顾日常操作与多阶段 SOP 深度执行
            ),
            llm_client=llm_client,
            tool_registry=tool_registry,
            skill_catalog=skill_catalog,
            exception_mapper=exception_mapper,
        )
        super().__init__(
            runner=runner,
            workspace_root=workspace_root,
        )


    @property
    def agent_id(self) -> str:
        return "local_sandbox_agent"


@AgentPluginCatalog.register_plugin(
    agent_id="mcp_tool_agent",
    description="外部 MCP 服务调用器：负责调用外部平台 API 与远程工具网关（如云流水线、外部系统数据查询）",
    plannable=True,
    default_llm_role="executor",
)
class McpToolAgent(BaseDeepToolAgent):
    """
    专司调用外部远程 MCP 服务的执行器（ephemeral 纯内存后端）：
    - 与本地磁盘与 Shell 物理隔离（enable_shell=False）；
    - 利用 DeepAgents 原生上下文管理自动压缩超长 MCP API 返回载荷。
    """

    _mcp_prompt = (
        "你是一个外部平台服务集成执行器（MCP Gateway Executor）。\n"
        "请主动调用已连接的外部 MCP 工具获取实时数据或触发远程流水线，"
        "对返回的结构化数据进行精准提炼后汇总返回。"
    )

    def __init__(
        self,
        llm_client: Any,
        tool_registry: Optional[ToolRegistryProtocol] = None,
        exception_mapper: Optional[RegistryExceptionMapper] = None,
    ) -> None:
        runner = DeepAgentWorkerRunner(
            spec=DeepWorkerSpec(
                worker_name=self.agent_id,
                system_prompt=self._mcp_prompt,
                backend_profile="ephemeral",
                enable_shell=False,
                recursion_limit=60,
            ),
            llm_client=llm_client,
            tool_registry=tool_registry,
            exception_mapper=exception_mapper,
        )
        super().__init__(runner=runner)

    @property
    def agent_id(self) -> str:
        return "mcp_tool_agent"
