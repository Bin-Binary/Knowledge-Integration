# /infra/deepagent/spec.py
from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

from langchain_core.language_models import BaseChatModel
from pydantic import BaseModel, ConfigDict, Field

from infra.backends.factory import BackendProfile
from infra.backends.permissions import PathAccessRule

# DeepAgents 原生注入的保留工具名集合（防止自定义 ToolProvider 重复注册引发冲突）
DEEPAGENTS_RESERVED_TOOL_NAMES: frozenset[str] = frozenset(
    {
        "ls",
        "read_file",
        "write_file",
        "edit_file",
        "glob",
        "grep",
        "execute",
        "task",
        "write_todos",
    }
)

# 子智能体默认继承的自定义增强工具白名单（原生文件工具由 deepagents 框架自动挂载）
SUBAGENT_INHERITED_READONLY_TOOLS: frozenset[str] = frozenset(
    {
        "git__log",
        "git__show_batch",
        "git__status_diff",
        "skill__read_doc",
    }
)


def extract_chat_models(llm_client: Any) -> Tuple[BaseChatModel, Optional[BaseChatModel]]:
    """
    从平台适配器/中间件洋葱链（ModelFailoverMiddleware -> LocalJsonHealerMiddleware -> HybridLangChainAdapter）
    中无损提取底层主、备 BaseChatModel 实例，供 create_deep_agent 使用。
    """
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
        raise TypeError(
            f"无法从 '{type(llm_client).__name__}' 中提取有效的 BaseChatModel 实例。"
        )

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

    return primary_model, backup_model


class DeepWorkerSpec(BaseModel):
    """单体 DeepAgent 工作节点不可变配置规范（Strict DIP：不反向依赖上层模块）"""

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
