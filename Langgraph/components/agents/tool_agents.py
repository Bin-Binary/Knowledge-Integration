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
                "所有读写操作必须落在该工作空间目录下"
                "必须使用基于 `/` 的虚拟相对路径（如 `/temp_repos`，严禁传入 `D:/...` 或 `D:\\...` 绝对路径）；"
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


_CODE_EXPLORER_SUBAGENT: dict[str, str] = {
    "name": "code_explorer",
    "description": (
        "高并发只读代码库与文档调研专家（Subagent）。"
        "擅长批量扫描目录、全文检索、"
        "一次性批量读取多个源码或文档文件以及查询 Git 历史，"
        "并返回高密度结构化技术摘要。"
    ),
    "system_prompt": (
        "你是一个高速、严谨的只读代码与架构调研专家（Code Explorer）。\n"
        "1. 每次收到调研任务时，必须在单轮响应中并发调用多个检索/批量读取工具，严禁逐个文件串行读取；\n"
        "2. 严格保持只读探索，不修改任何磁盘文件；\n"
        "3. 提炼出精准的文件路径、核心函数/类签名、调用链依赖与关键配置事实后，输出结构化高密度摘要供主控智能体直接落盘。"
    ),
}


@AgentPluginCatalog.register_plugin(
    agent_id="local_sandbox_agent",
    description="本地工作区沙箱执行器：负责目录浏览、文件读写编辑；Git 仓库管理（克隆、分支查询与切换、拉取、历史查询与对比）；受控 Shell 命令执行",
    plannable=True,
    default_llm_role="executor",
)
class LocalSandboxAgent(BaseDeepToolAgent):
    """专司本地工作区文件、Git 与受控 Shell 操作的沙箱执行器（由 GuardedLocalSandboxBackend 提供物理白名单隔离）"""

    _sandbox_prompt = (
        "你是一个本地工作区操作专家（Local Sandbox Executor）。\n"
        "请严格在授权的工作区白名单内使用原生工具与增强工具完成操作：\n"
        "- 单文件读写与局部修改使用 `read_file`、`write_file`、`edit_file`；批量读写多个文件必须优先使用 `builtin__read_multiple_files` 与 `builtin__write_multiple_files`，严禁一轮只调 1 个文件工具挤牙膏；\n"
        "- 多模块并行外包，当任务涉及2个及以上独立模块/目录时，"
        "必须在同一轮响应中并发调用多个 `task(subagent_type=\"code_explorer\", ...)` 同步并行调研，主智能体只负责汇总结果或最终落盘；\n"
        "- Git 查询与提交导出优先使用 `git__log`、`git__status_diff` 与 `git__show_batch`；\n"
        "- 仅在运行测试、构建或系统命令时调用 `execute`，获取真实输出后整理清晰摘要返回。"
    )

    def __init__(
        self,
        llm_client: Any,
        tool_registry: Optional[ToolRegistryProtocol] = None,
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
                internal_subagents=(_CODE_EXPLORER_SUBAGENT,),
                recursion_limit=160,
            ),
            llm_client=llm_client,
            tool_registry=tool_registry,
            exception_mapper=exception_mapper,
        )
        super().__init__(
            runner=runner,
            workspace_root=workspace_root
        )

    @property
    def agent_id(self) -> str:
        return "local_sandbox_agent"


@AgentPluginCatalog.register_plugin(
    agent_id="skill_executor_agent",
    description="受控技能执行器：严格按照外部技能手册（SKILL.md）及关联子技能规范执行多阶段标准化工作流",
    plannable=True,
    default_llm_role="executor",
)
class SkillExecutorAgent(BaseDeepToolAgent):
    """
    专司执行外部技能（Skill）标准化脚本与多阶段 SOP 流程的执行器：
    - 整合原生 SkillsMiddleware 渐进式加载 + SkillScriptToolProvider 受控脚本执行；
    - 装配并行只读 code_explorer 子智能体 + 300 步深度递归上限，实现多模块并发分析提速。
    """

    _skill_prompt = (
        "你是一个全自动、高可靠的技能规程执行器（Skill SOP Executor）。\n"
        "- 【多技能协同】若当前技能手册提及需要配合其他技能（如 `using-okl`、`okl-authoring`、`okl-deep-analysis`）"
        "或引用了子文档（如 `pipelines/...`、`references/...`），必须立即调用 `skill__read_doc` 查阅完整规范，严禁盲猜参数或格式；\n"
        "- 【优先专属脚本】必须直接调用已绑定的技能专属工具（格式：`<skill_name>__<script_name>`，如 `using-okl__okl`）驱动流程，"
        "禁止使用 `execute` 搜索脚本位置或手动拼接 `node` / `python` 命令；\n"
        "- 【拒绝示例占位符】手册中出现的本地路径、仓库名称（如 `ds-build` 等）均为示例占位符，严禁照抄，必须严格使用用户指定的真实路径；\n"
        "- 【连续执行不中断】本节点为无人值守后台执行模式，绝对禁止输出“请稍候”、“正在生成中”等半成品状态回复！"
        "必须持续调用工具完成全部阶段（scaffold -> 读取源码 -> write_file / edit_file 落盘 -> 校验收尾），直到所有产物真实写入磁盘后再输出最终总结；\n"
        "- 【单轮并发批量铁律（Parallel Tool Calls）】需要读取多个目录、分析多个文件或写入多个 Markdown 产物时，"
        "必须在**同一轮响应中并发发起多个工具调用**（或一次性调用 `builtin__read_multiple_files` / `builtin__write_multiple_files`），"
        "严禁一轮只调 1 个 `read_file` 或 `write_file` 挤牙膏！\n"
        "- 【多模块并行外包（task + code_explorer）】当调研或源码分析涉及 3 个及以上独立模块、子目录或核心流程时，"
        "必须在**同一轮响应中并发调用多个 `task(subagent_type=\"code_explorer\", ...)`** 同步并行拆解调研，"
        "主智能体只负责汇总各子智能体返回的结构化结论并调用批量写入工具完成最终落盘；\n"
        "- 【Git 专属工具优先】查询仓库提交历史或批量导出 Commit Diff 时，必须优先使用 `git__log` 与 `git__show_batch`，"
        "禁止通过 `execute` 手动设置 Git PATH 或拼接循环命令导出提交记录。"
        "- 【严禁用 execute 列目录】浏览目录结构或查找文件必须直接使用原生 `ls` 或 `glob` 工具，"
        "严禁通过 `execute` 运行 `dir`、`Get-ChildItem`、`tree` 或 `find` 命令。"

    )

    def __init__(
        self,
        llm_client: Any,
        tool_registry: Optional[ToolRegistryProtocol] = None,
        skill_catalog: Optional[SkillCatalogProtocol] = None,
        exception_mapper: Optional[RegistryExceptionMapper] = None,
        workspace_root: Optional[str] = None,
    ) -> None:
        self._skill_catalog = skill_catalog
        runner = DeepAgentWorkerRunner(
            spec=DeepWorkerSpec(
                worker_name=self.agent_id,
                system_prompt=self._skill_prompt,
                backend_profile="local_sandbox",
                workspace_root=workspace_root,
                enable_shell=True,
                internal_subagents=(_CODE_EXPLORER_SUBAGENT,),
                recursion_limit=300,
            ),
            llm_client=llm_client,
            tool_registry=tool_registry,
            skill_catalog=skill_catalog,
            exception_mapper=exception_mapper,
        )
        super().__init__(
            runner=runner,
            workspace_root=workspace_root
        )

    @property
    def agent_id(self) -> str:
        return "skill_executor_agent"

    def _extra_system_blocks(self, context: RouteContext) -> List[str]:
        """单步直达调用时，补充当前节点授权的外部技能目录摘要"""
        if self._skill_catalog is None or "【匹配的技能操作规程" in context.current_input:
            return []

        skills = self._skill_catalog.list_skills_for_agent(self.agent_id)
        if not skills:
            return []

        lines = ["【当前节点已授权的外部技能】"]
        for s in skills:
            lines.append(f"- `{s.name}`: {s.description}")
        return ["\n".join(lines)]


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
