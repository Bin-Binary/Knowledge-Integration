# /infra/deepagent/spec.py
from __future__ import annotations

import logging
from typing import Any, Dict, Optional, Tuple

from langchain_core.language_models import BaseChatModel
from pydantic import BaseModel, ConfigDict, Field

from infra.backends.factory import BackendProfile
from infra.backends.permissions import PathAccessRule
from infra.llm import ResilientChatModel

logger = logging.getLogger(__name__)

DEEPAGENTS_RESERVED_TOOL_NAMES: frozenset[str] = frozenset(
    {"ls", "read_file", "write_file", "edit_file", "glob", "grep", "execute"}
)

SUBAGENT_INHERITED_READONLY_TOOLS: frozenset[str] = frozenset(
    {
        "git__log",
        "git__show_batch",
        "git__status_diff",
        "think__reflect_and_plan",
        "memory__store_note",
        "memory__search",
        "memory__read_refs",
        "cybernetics__culminate_process",
        "cybernetics__reinject_baseline",

    }
)

def extract_chat_models(llm_client: Any) -> Tuple[BaseChatModel, Optional[BaseChatModel]]:
    """
    提取底层高可用 BaseChatModel：
    - 若本身已是 ResilientChatModel 或其上层适配器，直接原样透传（零重复嵌套）；
    - 兼容旧式中间件洋葱链剥离。
    """
    if isinstance(llm_client, ResilientChatModel):
        return llm_client, llm_client.backup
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
    if isinstance(primary_model, ResilientChatModel):
        return primary_model, primary_model.backup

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
    max_rounds: int = 24                  # 原为 10，对齐主配置 worker.max_rounds
    recursion_limit: int = 160            # 原为 120，对齐主配置 worker.recursion_limit
    recursion_per_round: int = 4
    enable_in_task_compaction: bool = True
    in_task_keep_recent: int = 12
    tool_msg_threshold: int = 4096        # 原为 500（极易导致 inspect 结果被提前折叠），对齐主配置 4096
    max_context_bytes: int = 196608       # 原为 32768，对齐主配置 196608
    max_read_file_chars: int = 8000       # 原为 6000
    max_parallel_reads: int = 4
    enable_read_cache: bool = True
    baseline_ttl_seconds: Dict[str, int] = Field(
        default_factory=lambda: {
            "HIGHLY_COMPRESSED": 300,
            "PARAMETRIC_DYNAMIC": 1800,
            "IMMUNE_OR_STATIC": 86400,
        }
    )
