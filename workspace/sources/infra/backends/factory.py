# infra/backends/factory.py
from __future__ import annotations

from pathlib import Path
from typing import Literal, Optional, Sequence

from deepagents.backends import StateBackend
from deepagents.backends.protocol import BackendProtocol

from infra.backends.filesystem import GuardedFilesystemBackend
from infra.backends.permissions import (
    WIKI_THREE_STAGE_RULES,
    PathAccessRule,
    WorkspacePathGuard,
)
from infra.backends.sandbox import DEFAULT_SHELL_TIMEOUT_SEC, GuardedLocalSandboxBackend

BackendProfile = Literal["ephemeral", "wiki_restricted", "local_sandbox"]


class BackendFactory:
    """
    DeepAgents 存储与执行后端工厂：
    - ephemeral: 纯内存 StateBackend，零宿主机副作用
    - wiki_restricted: 专为知识库三阶段目录设计的受控后端（debug 可写，gold/release 强制只读）
    - local_sandbox: 受控本地沙箱后端，解锁原生文件系统工具 + execute Shell 工具
    """

    @staticmethod
    def create(
        profile: BackendProfile = "ephemeral",
        *,
        workspace_root: Optional[str | Path] = None,
        allowed_roots: Optional[Sequence[str | Path]] = None,
        extra_rules: Sequence[PathAccessRule] = (),
        enable_shell: bool = False,
        shell_timeout_sec: float = DEFAULT_SHELL_TIMEOUT_SEC,
    ) -> BackendProtocol:
        if profile == "ephemeral":
            return StateBackend()

        primary = Path(workspace_root).resolve() if workspace_root else Path.cwd().resolve()
        roots: list[str | Path] = [primary]
        if allowed_roots:
            for r in allowed_roots:
                resolved = Path(r).resolve()
                if resolved not in roots:
                    roots.append(resolved)

        if profile == "wiki_restricted":
            rules = (*WIKI_THREE_STAGE_RULES, *extra_rules)
            guard = WorkspacePathGuard(roots, rules=rules)
            return GuardedFilesystemBackend(root_dir=primary, guard=guard, virtual_mode=True)

        if profile == "local_sandbox":
            guard = WorkspacePathGuard(roots, rules=extra_rules)
            if enable_shell:
                return GuardedLocalSandboxBackend(
                    root_dir=primary,
                    guard=guard,
                    timeout_sec=shell_timeout_sec,
                )
            return GuardedFilesystemBackend(root_dir=primary, guard=guard, virtual_mode=True)

        raise ValueError(f"Unsupported backend profile: '{profile}'")
