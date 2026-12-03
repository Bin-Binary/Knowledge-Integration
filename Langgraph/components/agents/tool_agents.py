# /components/agents/tool_agents.py
from typing import List, Optional

from protocols.llm import ToolCallingLLMProtocol
from protocols.integration import SkillCatalogProtocol, ToolRegistryProtocol
from schemas import RouteContext
from components.agents.base_tool_agent import BaseToolCallingAgent
from components.agents.registry import AgentPluginCatalog


@AgentPluginCatalog.register_plugin(
    agent_id="local_sandbox_agent",
    description="本地工作区沙箱执行器：负责目录浏览（list_dir）、文件读写（read_file/write_file）、Git 历史查询与受控 Shell 命令执行",
    plannable=True,
    default_llm_role="executor",
)
class LocalSandboxAgent(BaseToolCallingAgent):
    """专司本地工作区文件与 Shell 操作的沙箱执行器"""

    _system_prompt = (
        "你是一个本地工作区操作专家（Local Sandbox Executor）。\n"
        "请严格在授权的工作区白名单内使用内置工具完成操作：读取多文件优先使用 `builtin__read_multiple_files` 或 `builtin__grep_search`，"
        "Git 查询与提交导出优先使用 `git__log` 与 `git__show_batch`，获取真实输出后整理清晰摘要返回。"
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
class SkillExecutorAgent(BaseToolCallingAgent):
    """专司执行外部技能（Skill）标准化脚本与多阶段 SOP 流程的执行器"""

    _max_tool_rounds = 60  # 对齐 OpenCode 等 Coding Agent，支持完整的多阶段知识库生成与深挖循环
    _system_prompt = (
        "你是一个全自动、高可靠的技能规程执行器（Skill SOP Executor）。\n"
        "1. 【多技能协同】若当前技能手册提及需要配合其他技能（如 `using-okl`、`okl-authoring`、`okl-deep-analysis`）"
        "或引用了子文档（如 `pipelines/...`、`references/...`），必须立即调用 `skill__read_doc` 查阅完整规范，严禁盲猜参数或格式；\n"
        "2. 【优先专属脚本】必须直接调用已绑定的技能专属工具（格式：`<skill_name>__<script_name>`，如 `using-okl__okl`）驱动流程，"
        "禁止使用 `builtin__run_shell` 搜索脚本位置或手动拼接 `node` 命令；\n"
        "3. 【拒绝示例占位符】手册中出现的本地路径、仓库名称（如 `ds-build` 等）均为示例占位符，严禁照抄，必须严格使用用户指定的真实路径；\n"
        "4. 【连续执行不中断】本节点为无人值守后台执行模式，绝对禁止输出“请稍候”、“正在生成中”等半成品状态回复！"
        "必须持续调用工具完成全部阶段（scaffold -> 读取源码 -> write_file 落盘 -> 校验收尾），直到所有产物真实写入磁盘后再输出最终总结；\n"
        "5. 【批量文件优先】需要查阅多个文件（如 `check-history` 记录、多个知识库模块文档或源码）时，"
        "必须优先使用 `builtin__read_multiple_files` 一次性传入所有目标路径，或使用 `builtin__grep_search` 精准检索关键内容；"
        "严禁通过循环调用 `builtin__read_file` 或 `builtin__run_shell`（如 `type`/`cat`）逐个文件读取，最大限度压缩工具调用轮次；\n"
        "6. 【Git 专属工具优先】查询仓库提交历史或批量导出 Commit Diff 时，必须优先使用 `git__log` 与 `git__show_batch`，"
        "禁止通过 `builtin__run_shell` 手动设置 Git PATH 或拼接循环命令导出提交记录。"
    )

    def __init__(
        self,
        llm_client: ToolCallingLLMProtocol,
        tool_registry: Optional[ToolRegistryProtocol] = None,
        skill_catalog: Optional[SkillCatalogProtocol] = None,
    ) -> None:
        super().__init__(llm_client=llm_client, tool_registry=tool_registry)
        self._skill_catalog = skill_catalog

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
class McpToolAgent(BaseToolCallingAgent):
    """专司调用外部远程 MCP 服务的执行器"""

    _system_prompt = (
        "你是一个外部平台服务集成执行器（MCP Gateway Executor）。\n"
        "请主动调用已连接的外部 MCP 工具获取实时数据或触发远程流水线，并准确汇总返回结果。"
    )

    @property
    def agent_id(self) -> str:
        return "mcp_tool_agent"
