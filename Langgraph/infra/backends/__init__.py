# infra/backends/__init__.py
from .factory import BackendFactory, BackendProfile
from .filesystem import GuardedFilesystemBackend
from .permissions import (
    DEFAULT_DENIED_PATTERNS,
    WIKI_THREE_STAGE_RULES,
    PathAccessRule,
    WorkspacePathGuard,
)
from .sandbox import GuardedLocalSandboxBackend
# 放在项目最顶部入口（如 main.py 或 infra/backends/__init__.py 第一行）
import os
import sys

os.environ.setdefault("PYTHONUTF8", "1")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

if sys.platform == "win32":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

__all__ = [
    "BackendFactory",
    "BackendProfile",
    "GuardedFilesystemBackend",
    "GuardedLocalSandboxBackend",
    "WorkspacePathGuard",
    "PathAccessRule",
    "WIKI_THREE_STAGE_RULES",
    "DEFAULT_DENIED_PATTERNS",
]
