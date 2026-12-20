# /infra/tools/frame_knowledge_tools.py
"""知识底座运行时工具：语义激活、拓扑勘察与自然语言建框三条粗粒度通道。"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field

from infra.observability import emit_component_status
from infra.tools.registry import ToolProviderCatalog
from protocols.knowledge import FrameKnowledgeProtocol

MAX_PREFIX_CHARS = 6000
NOT_ACTIVATED_HINT = "未命中任何框架，请按通用推理继续。"


class _ActivatePrefixInput(BaseModel):
    query: str = Field(description="用户问题、任务描述或代码上下文摘要（中英文均可）")
    include_draft: bool = Field(default=False, description="是否把草稿框架纳入激活候选（生产默认关闭）")


class _InspectFrameInput(BaseModel):
    frame_name: str = Field(description="要勘察的框架名（如 Build_failure 或 Artifact_missing）")


class _CreateFrameInput(BaseModel):
    instruction: str = Field(description="自然语言建框需求：场景、核心参与者、触发条件与结果")
    status: str = Field(default="draft", description="落盘状态：'draft' 草稿待验证 / 'verified' 已验证")


def _topology_payload(view: Any) -> Dict[str, Any]:
    """把拓扑视图压缩为轻量 JSON（避免把整库定义灌入上下文）"""
    frame = getattr(view, "frame", None)
    if frame is None:
        return {"frame_name": getattr(view, "frame_name", ""), "found": False}
    return {
        "frame_name": frame.frame_name,
        "found": True,
        "status": frame.status,
        "definition": frame.definition,
        "is_lexical": frame.is_lexical,
        "lex_units": list(frame.lex_units),
        "frame_elements": [element.model_dump() for element in frame.frame_elements],
        "relations": [relation.model_dump(mode="json") for relation in frame.relations],
        "source_info_ids": list(frame.source_info_ids),
        "upstream": [list(edge) for edge in view.upstream],
        "downstream": [list(edge) for edge in view.downstream],
        "see_also": list(view.see_also),
    }


@ToolProviderCatalog.register_provider(provider_id="frame_knowledge_tools", priority=14)
class FrameKnowledgeToolProvider:
    """知识底座工具提供者：仅依赖 FrameKnowledgeProtocol，零反向实现耦合"""

    def __init__(self, knowledge_engine: Optional[FrameKnowledgeProtocol] = None) -> None:
        self._engine = knowledge_engine

    async def _activate_prefix(self, query: str, include_draft: bool = False) -> str:
        if self._engine is None:
            return "[KNOWLEDGE_DISABLED] 知识底座未装配。"
        if not query or not query.strip():
            return "参数错误: query 不能为空"
        result = self._engine.activate_prefix(query.strip(), include_draft=include_draft)
        if not getattr(result, "is_activated", False):
            return NOT_ACTIVATED_HINT
        entry = ", ".join(item.frame_name for item in result.entry_frames)
        prefix = (result.rendered_prefix or "")[:MAX_PREFIX_CHARS]
        emit_component_status(f"📚 **[框架激活]** {entry}\n", phase="knowledge_activate")
        return f"激活框架: {entry}\n证据句柄: {list(result.source_info_ids)}\n\n{prefix}"

    async def _inspect_frame(self, frame_name: str) -> str:
        if self._engine is None:
            return "[KNOWLEDGE_DISABLED] 知识底座未装配。"
        name = (frame_name or "").strip()
        if not name:
            return "参数错误: frame_name 不能为空"
        payload = _topology_payload(self._engine.inspect_frame(name))
        return json.dumps(payload, ensure_ascii=False)

    async def _create_frame(self, instruction: str, status: str = "draft") -> str:
        if self._engine is None:
            return "[KNOWLEDGE_DISABLED] 知识底座未装配。"
        if not instruction or not instruction.strip():
            return "参数错误: instruction 不能为空"
        frame = await self._engine.create_from_prompt(
            instruction.strip(), status="verified" if status == "verified" else "draft"
        )
        emit_component_status(f"🧩 **[框架建框]** {frame.frame_name}\n", phase="knowledge_create")
        return json.dumps({
            "frame_name": frame.frame_name, "status": frame.status,
            "lex_units": list(frame.lex_units), "source_info_ids": list(frame.source_info_ids),
        }, ensure_ascii=False)

    def get_tools_for_agent(self, agent_name: str) -> List[BaseTool]:
        if self._engine is None:
            return []
        return [
            StructuredTool.from_function(
                coroutine=self._activate_prefix,
                name="knowledge__activate_prefix",
                description=(
                    "【框架语义激活】按当前问题唤醒知识底座中的场景框架，返回框架名、证据句柄与静态认知前缀，"
                    "用于在动手前获得领域共识与判别标准，避免重复踩坑。"
                ),
                args_schema=_ActivatePrefixInput,
            ),
            StructuredTool.from_function(
                coroutine=self._inspect_frame,
                name="knowledge__inspect_frame",
                description=(
                    "【框架拓扑勘察】读取单个框架的完整定义、核心框架元素、激活词元、证据指针与上下游关系，"
                    "用于核实某个故障类型或业务场景的既有知识边界。"
                ),
                args_schema=_InspectFrameInput,
            ),
            StructuredTool.from_function(
                coroutine=self._create_frame,
                name="knowledge__create_frame",
                description=(
                    "【自然语言建框】把新的故障模式或业务场景沉淀为框架事实源，默认以草稿状态落盘等待人工验证。"
                ),
                args_schema=_CreateFrameInput,
            ),
        ]