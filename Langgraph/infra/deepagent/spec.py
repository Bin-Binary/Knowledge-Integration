# /infra/deepagent/spec.py
from __future__ import annotations

import logging
from typing import Any, List, Optional, Tuple, Dict

from langchain_core.callbacks import AsyncCallbackManagerForLLMRun, CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage
from langchain_core.outputs import ChatResult
from langchain_core.runnables import Runnable
from openai import BadRequestError
from pydantic import BaseModel, ConfigDict, Field

from infra.backends.factory import BackendProfile
from infra.backends.permissions import PathAccessRule
from infra.middlewares.model_failover import (
    DEFAULT_FAILOVER_EXCEPTIONS,
    is_transient_gateway_bad_request,
)

logger = logging.getLogger(__name__)

DEEPAGENTS_RESERVED_TOOL_NAMES: frozenset[str] = frozenset(
    {"ls", "read_file", "write_file", "edit_file", "glob", "grep", "execute", "task", "write_todos"}
)

SUBAGENT_INHERITED_READONLY_TOOLS: frozenset[str] = frozenset(
    {"git__log", "git__show_batch", "git__status_diff", "skill__read_doc", "think__reflect_and_plan"}
)


class ResilientChatModel(BaseChatModel):
    """
    底层原生 BaseChatModel 高可用包装器：
    - 统一承载网关瞬态 400 JSON 抽风原地重发 1 次 + 主备模型透明容灾；
    - 完整透传 bind_tools / with_structured_output，使上层适配器与 DeepAgents 零重复容灾代码。
    """

    primary: BaseChatModel
    backup: Optional[BaseChatModel] = None
    failover_exceptions: Tuple[type[BaseException], ...] = DEFAULT_FAILOVER_EXCEPTIONS

    @property
    def _llm_type(self) -> str:
        return f"resilient_{self.primary._llm_type}"

    def bind_tools(self, tools: Any, **kwargs: Any) -> Runnable[Any, Any]:
        bound_primary = self.primary.bind_tools(tools, **kwargs)
        if self.backup is None:
            return bound_primary
        bound_backup = self.backup.bind_tools(tools, **kwargs)
        return bound_primary.with_fallbacks([bound_backup], exceptions_to_handle=(*self.failover_exceptions, BadRequestError))

    def _generate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        return self.primary._generate(messages, stop=stop, run_manager=run_manager, **kwargs)

    async def _agenerate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[AsyncCallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        try:
            return await self.primary._agenerate(messages, stop=stop, run_manager=run_manager, **kwargs)
        except Exception as err:
            if is_transient_gateway_bad_request(err):
                logger.warning("[ResilientChatModel] 网关瞬态 400 JSON 抽风，原地重试主模型一次...")
                try:
                    return await self.primary._agenerate(messages, stop=stop, run_manager=run_manager, **kwargs)
                except Exception as retry_err:
                    err = retry_err

            if self.backup is None or not isinstance(err, (*self.failover_exceptions, BadRequestError)):
                raise err

            logger.warning("[ResilientChatModel] 主模型失败 (%s)，切换备用模型容灾...", type(err).__name__)
            try:
                return await self.backup._agenerate(messages, stop=stop, run_manager=run_manager, **kwargs)
            except Exception as backup_err:
                raise backup_err from err


def extract_chat_models(llm_client: Any) -> Tuple[BaseChatModel, Optional[BaseChatModel]]:
    """从平台中间件洋葱链剥离底层主、备 BaseChatModel，并自动包裹为统一的 ResilientChatModel"""
    if isinstance(llm_client, BaseChatModel):
        return llm_client, None

    curr = llm_client
    backup_wrapper = None

    for _ in range(5):
        if hasattr(curr, "_primary"):
            backup_wrapper = getattr(curr, "_backup", None)
            curr = getattr(curr, "_primary")
        elif hasattr(curr, "_inner"):
            curr = getattr(curr, "_inner")
        else:
            break

    primary_model = getattr(curr, "chat_model", curr)
    if not isinstance(primary_model, BaseChatModel):
        raise TypeError(f"无法从 '{type(llm_client).__name__}' 中提取有效的 BaseChatModel 实例。")

    backup_model: Optional[BaseChatModel] = None
    if backup_wrapper is not None:
        b_curr = backup_wrapper
        for _ in range(5):
            if hasattr(b_curr, "_inner"):
                b_curr = getattr(b_curr, "_inner")
            else:
                break
        candidate = getattr(b_curr, "chat_model", b_curr)
        if isinstance(candidate, BaseChatModel):
            backup_model = candidate

    unified_model = ResilientChatModel(primary=primary_model, backup=backup_model)
    return unified_model, backup_model


class DeepWorkerSpec(BaseModel):
    """单体 DeepAgent 工作节点不可变配置规范"""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    worker_name: str
    system_prompt: str
    backend_profile: BackendProfile = "ephemeral"
    workspace_root: Optional[str] = None
    allowed_roots: Tuple[str, ...] = ()
    extra_path_rules: Tuple[PathAccessRule, ...] = ()
    enable_shell: bool = False
    shell_timeout_sec: float = 60.0
    skills_dirs: Tuple[str, ...] = ()
    internal_subagents: Tuple[Dict[str, Any], ...] = ()
    local_interrupt_on: Dict[str, Any] = Field(default_factory=dict)
    enable_telemetry: bool = True
    recursion_limit: int = 80
    enable_in_task_compaction: bool = True
    in_task_keep_recent: int = 12
