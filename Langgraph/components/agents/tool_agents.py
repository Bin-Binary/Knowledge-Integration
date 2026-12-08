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
            "（Windows 环境严禁使用 `pwd`、`ls`、`mkdir -p`、`rm -rf` 等 Linux 命令）"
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
        """流式适配：逐步吐出工具执行轨迹与最终答复块"""
        resp = await self.run(context, decision)
        for step in resp.steps:
            yield step
        if resp.final_answer:
            yield AgentToken(content=resp.final_answer)
        yield resp

_EXPLORER_SUBAGENT: dict[str, str] = {
    "name": "_explorer_subagent",
    "description": (
        "高并发只读调研专家（Subagent）。"
        "擅长批量扫描目录、全文检索、"
        "一次性批量读取多个文件以及查询 Git 历史，"
        "并返回带精确原文位置锚点的高密度结构化事实简报。"
    ),
    "system_prompt": (
        "你是一个高速、严谨的只读调研专家（Readonly Explorer）。\n"
        "1. 每次收到调研任务时，必须在单轮响应中并发调用多个 `read_file` / `grep` / `glob` 工具，严禁逐个文件串行读取；\n"
        "2. 严格保持只读探索，不修改任何磁盘文件；\n"
        "3. 输出高密度结构化事实简报：必须保留**精确来源路径、原文位置锚点（如起止行号、章节标题或配置键名）以及完整的关键事实与规则细节**（避免过度抽象丢失核心依据，同时避免无意义地整文件全文搬运）；\n"
        "4. 若上游错误派发了创建/写入/修改文件的指令，立即停止写入动作，仅返回调研结论并提示主控智能体自行调用工具落盘。\n"
        "5. 遇到复杂目标需梳理多轮检索思路时，可先调用 `think__reflect_and_plan` 整理思路。\n"
        "6. 【强制引用落盘】调研提炼的源码细节、标识符清单或契约规则若超过 500 字，必须调用 `memory__store_note` 存入工作记忆，向主控智能体仅返回 `[MemoryRef: info_xxx]` 引用句柄与 60 字以内核心摘要，严禁直接返回大段原文。"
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
        "- 【多模块并行外包】涉及 2 个及以上独立子目标时，必须在同一轮响应中并发调用多个 `task`：\n"
        "  * 仅需摸底检索、定位目标或提炼事实时，派发 `_explorer_subagent` 获取带精确位置锚点的结构化简报；\n"
        "  * 需要基于本地文件批量生成或修改多份产物落盘时，直接并发派发 `general-purpose`（传入目标文件列表与输出路径），由其在独立上下文中按需直读原文并调用 `write_file` 落盘，主智能体避免作为大段文本中转站；\n"
        "- 【Git 专属工具】Git 查询与提交导出优先使用 `git__log`、`git__status_diff` 与 `git__show_batch`；\n"
        "- 【探索未知仓库目录结构】优先使用 `glob(pattern=\"**/*\")` 一次性列出全量文件树，避免逐层多次调用 `ls`；\n"
        "- 【不要重复】已在当前对话上下文中读取过的 `SKILL.md` 规范无需重复读取，直接按规范执行下一步工具调用。\n"
        "- 【复杂节点先思后行】仅在遇到多分支决策、工具执行报错需排查原因、或信息量庞大需梳理后续微步骤时，调用 `think__reflect_and_plan` 整理思路；简单单步操作直接调用目标工具，切勿无意义空转思考。\n"
        "- 【引用记忆接力与禁重读】凡上游（或先前探索）已返回 `[MemoryRef: info_xxx]` 的模块，严禁再次 `read_file` 或 `grep` 重复扫描原文件；派发 `general-purpose` 撰写文档或修改代码时，直接将 `info_xxx` 传入任务指令，要求其首轮即调用 `memory__read_refs(['info_xxx'])` 获取 100% 无损原文后直接并发落盘。\n"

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
