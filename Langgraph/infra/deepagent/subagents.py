# infra/deepagent/subagents.py
from __future__ import annotations

import logging
import platform
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from langchain_core.tools import BaseTool

from infra.deepagent.spec import SUBAGENT_INHERITED_READONLY_TOOLS, DeepWorkerSpec
from infra.middlewares.deepagent_bridge import DeepAgentGuardMiddleware
from infra.middlewares.deepagent_context_window import DeepAgentContextWindowMiddleware
from infra.middlewares.deepagent_telemetry import DeepAgentTelemetryMiddleware
from infra.middlewares.deepagent_tool_sanitizer import DeepAgentToolSanitizerMiddleware
from infra.registry_exception_mapper import RegistryExceptionMapper
from infra.sanitization_pipeline import InputSanitizationPipeline

logger = logging.getLogger(__name__)


def load_agents_contract(workspace_root: Optional[str]) -> str:
    """编译期从工作区根目录加载 AGENTS.md 公共环境契约并渲染动态变量"""
    if not workspace_root or not str(workspace_root).strip():
        return ""
    resolved_ws = Path(workspace_root).resolve()
    agents_md_path = resolved_ws / "AGENTS.md"
    if not agents_md_path.is_file():
        logger.warning("[DeepAgentRuntime] 未找到环境契约文件: %s", agents_md_path)
        return ""
    raw = agents_md_path.read_text(encoding="utf-8")
    return (
        raw.replace("{{WORKSPACE_ROOT}}", str(resolved_ws))
        .replace("{{OS_NAME}}", platform.system())
    )


def build_worker_middlewares(
    *,
    scoped_name: str,
    spec: DeepWorkerSpec,
    effective_ws: Optional[str],
    sanitizer: Optional[InputSanitizationPipeline] = None,
    exception_mapper: Optional[RegistryExceptionMapper] = None,
    max_rounds: Optional[int] = None,
) -> List[Any]:
    """统一构建主智能体或子智能体的洋葱中间件链"""
    mws: List[Any] = [
        DeepAgentGuardMiddleware(
            worker_name=scoped_name,
            sanitizer=sanitizer,
            exception_mapper=exception_mapper,
        ),
        DeepAgentTelemetryMiddleware(
            worker_name=scoped_name,
            emit_telemetry=spec.enable_telemetry,
        ),
    ]
    if spec.enable_in_task_compaction:
        mws.append(
            DeepAgentContextWindowMiddleware(
                worker_name=scoped_name,
                keep_recent=spec.in_task_keep_recent,
                max_rounds=max_rounds,
            )
        )
    if effective_ws:
        mws.append(DeepAgentToolSanitizerMiddleware(workspace_root=effective_ws))
    return mws


def prepare_subagents(
    spec: DeepWorkerSpec,
    *,
    safe_tools: Sequence[BaseTool],
    effective_ws: Optional[str],
    agents_contract: str = "",
    sanitizer: Optional[InputSanitizationPipeline] = None,
    exception_mapper: Optional[RegistryExceptionMapper] = None,
) -> Optional[List[Dict[str, Any]]]:
    """为内部子智能体注入公共环境契约、增强工具白名单与独立遥测/窗口/路径中间件链"""
    tool_by_name: Dict[str, BaseTool] = {t.name: t for t in safe_tools}
    inherited_readonly_tools: List[BaseTool] = [
        t for t in safe_tools if t.name in SUBAGENT_INHERITED_READONLY_TOOLS
    ]

    subagent_list: List[Dict[str, Any]] = list(spec.internal_subagents) if spec.internal_subagents else []
    if subagent_list and not any(str(sa.get("name")) == "general-purpose" for sa in subagent_list):
        subagent_list.append(
            {
                "name": "general-purpose",
                "description": (
                    "通用并发执行子智能体：擅长多文件并发读取、源码分析与按目标路径并发批量落盘知识文档。"
                ),
                "system_prompt": (
                    "你是一个高效、严谨的并发执行子智能体。\n"
                    "1. 读取多个源码文件时，必须在同一轮响应中并发调用多个 `read_file`；\n"
                    "2. 生成多个输出文件时，必须在同一轮响应中并发调用多个 `write_file` 直接落盘到指定虚拟路径（必须以 `/` 开头）；\n"
                    "3. 完成后仅返回已落盘文件路径列表及简短执行摘要。"
                ),
            }
        )

    if not subagent_list:
        return None

    contract_suffix = f"\n\n{agents_contract}" if agents_contract else ""
    prepared: List[Dict[str, Any]] = []

    for sa in subagent_list:
        sa_copy = dict(sa)
        sa_name = str(sa_copy.get("name", "unnamed_subagent"))
        explicit_tools = sa_copy.get("tools")

        if "middleware" not in sa_copy:
            sa_copy["middleware"] = build_worker_middlewares(
                scoped_name=f"{spec.worker_name}/{sa_name}",
                spec=spec,
                effective_ws=effective_ws,
                sanitizer=sanitizer,
                exception_mapper=exception_mapper,
                max_rounds=8,
            )

        if contract_suffix and sa_copy.get("system_prompt"):
            sa_copy["system_prompt"] = str(sa_copy["system_prompt"]) + contract_suffix

        if explicit_tools is None:
            if inherited_readonly_tools:
                sa_copy["tools"] = list(inherited_readonly_tools)
                logger.info(
                    "[DeepAgentRuntime:%s] 子智能体 '%s' 自动继承 %d 个批量增强工具: %s",
                    spec.worker_name,
                    sa_name,
                    len(inherited_readonly_tools),
                    [t.name for t in inherited_readonly_tools],
                )
        elif isinstance(explicit_tools, Sequence) and not isinstance(explicit_tools, (str, bytes)):
            resolved_tools: List[BaseTool] = []
            for item in explicit_tools:
                if isinstance(item, BaseTool):
                    resolved_tools.append(item)
                elif isinstance(item, str) and item in tool_by_name:
                    resolved_tools.append(tool_by_name[item])
            sa_copy["tools"] = resolved_tools

        prepared.append(sa_copy)

    return prepared
    
