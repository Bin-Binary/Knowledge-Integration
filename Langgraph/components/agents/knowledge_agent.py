"""知识底座专用 Agent：通过 DeepAgentWorkerRunner 挂载 8 个知识工具，支持自然语言驱动的框架 CRUDQ 全生命周期。"""
from __future__ import annotations

import logging
from typing import Any, AsyncIterator, List, Optional

from components.agents.registry import AgentPluginCatalog
from infra.deepagent.runner import DeepAgentWorkerRunner
from infra.deepagent.spec import DeepWorkerSpec
from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool
from protocols.integration import ToolRegistryProtocol
from schemas import AgentResponse, AgentStep, AgentToken, RouteContext, RouteDecision

logger = logging.getLogger(__name__)

_KNOWLEDGE_SYSTEM_PROMPT = (
    "你是框架语义知识底座管理专家，遵循“复用好过新建”原则，负责知识库的全生命周期管理。\n\n"
    "【可用工具（8 条通道）】\n"
    "1. knowledge__seed — 按英文激活词（如 ['create']、['translate']）检索本地 framenet_v17 原生语料并懒加载物化为受保护种子\n"
    "2. knowledge__activate_prefix — 按问题激活领域框架（含 include_draft 控制草稿隔离），获取认知前缀与证据句柄\n"
    "3. knowledge__read_refs — 按 info_id 列表二阶水合原始代码或文档切片正文\n"
    "4. knowledge__inspect — 探索已入库的全库目录（catalog）或单框架拓扑与上下游关系树（frame）\n"
    "5. knowledge__create — 建框（from_prompt 自然语言建框 / from_uri 源码摄入 / split 父框架裂变派生）\n"
    "6. knowledge__update — 原地更新（enrich 追加词元 / add_relation 添加关系边 / prune_infos 按URI前缀级联清理切片）\n"
    "7. knowledge__delete — 安全删除（restrict 默认阻断 / reparent 继承重挂载 / prune_edges 强制剥离）\n"
    "8. knowledge__admin — 全库健康自愈校验（verify）与原生 FrameNet v17 XML 导出（export_xml）\n\n"
    "【全生命周期操作规程】\n"
    "1. 新建与种子复用（Creation & Seed）：\n"
    "   - 遵循“复用好过新建”：建框前先用 knowledge__inspect(mode='catalog') 查重；若用户提出通用语义（如“初始化创建语义种子”）或未指定原生父框架名，必须先将核心概念转为英文词元调用 knowledge__seed 懒加载原生种子并获取精确框架名，再决定直接复用或通过 knowledge__create 继承建框（支持传入 status='draft' 归档未确认的异常日志草稿）。\n"
    "   - 若为全新领域独立概念且无原生上位语义（如熔断器），直接用 knowledge__create(mode='from_prompt') 生成根框架；学习源码用 mode='from_uri'；细化已有框架用 mode='split'。\n"
    "2. 更新与防环（Update）：\n"
    "   - 补充触发词调用 action='enrich'，不得改动原定义与槽位；建立依赖或继承边调用 action='add_relation'，若底层触发 DAG 环路拒绝，必须向用户明确说明环路原因；清理废弃源文件切片调用 action='prune_infos'。\n"
    "3. 查询与唤醒（Query & Activation）：\n"
    "   - 回答领域约束或排查问题时，先用 knowledge__activate_prefix 唤醒框架并严格围绕激活的 Core FEs 作答；若返回未命中，按通用推理正常回答（无关闲聊不强行套用框架）。\n"
    "   - 用户索要原始出处时调用 knowledge__read_refs；查看目录与上下游依赖树调用 knowledge__inspect。\n"
    "4. 删除与保护（Deletion）：\n"
    "   - 默认使用 policy='restrict' 执行删除；若被下游子框架依赖阻断或命中原生种子保护，必须向用户清晰报告被拒绝的原因及受影响的依赖框架；仅当用户明确要求跨级重挂载时才使用 policy='reparent'。\n"
    "5. 运维与汇报（Admin & Output）：\n"
    "   - 健康检查与 XML 导出调用 knowledge__admin；所有操作完成后用简洁中文汇报结果、核心槽位/关系及影响范围。"
)


@AgentPluginCatalog.register_plugin(
    agent_id="knowledge_agent",
    description="知识底座全生命周期管理代理：支持框架语义知识库的种子初始化、激活、查询、建框、更新、删除与运维",
    plannable=True,
    default_llm_role="executor",
)
class KnowledgeAgent:
    """知识底座 Agent：封装 DeepAgentWorkerRunner 并注入知识工具集。"""

    def __init__(
        self,
        llm_client: Any,
        tool_registry: Optional[ToolRegistryProtocol] = None,
    ) -> None:
        self._runner = DeepAgentWorkerRunner(
            DeepWorkerSpec(
                worker_name="knowledge_agent",
                system_prompt=_KNOWLEDGE_SYSTEM_PROMPT,
                backend_profile="ephemeral",
                enable_shell=False,
                enable_telemetry=True,
                enable_in_task_compaction=True,
            ),
            llm_client=llm_client,
            tool_registry=tool_registry,
        )

    @property
    def agent_id(self) -> str:
        return "knowledge_agent"

    def apply_budget(self, *, max_rounds: Optional[int] = None) -> None:
        self._runner.apply_budget(max_rounds=max_rounds)

    async def run(self, context: RouteContext, decision: RouteDecision) -> AgentResponse:
        return await self._runner.run(context)

    async def stream(
        self,
        context: RouteContext,
        decision: RouteDecision,
    ) -> AsyncIterator[AgentStep | AgentToken | AgentResponse]:
        response = await self.run(context, decision)
        for step in response.steps:
            yield step
        yield response
