# infra/backends/permissions.py
from __future__ import annotations

import fnmatch
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Optional, Sequence, Tuple

FileOperation = Literal["read", "write", "edit", "list", "search"]

# 全局默认拦截的敏感路径/文件模式（防止密钥、证书与 Git 内部元数据泄露）
DEFAULT_DENIED_PATTERNS: Tuple[str, ...] = (
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    ".git/*",
    ".git/**",
)


@dataclass(frozen=True)
class PathAccessRule:
    """单条声明式文件系统路径访问规则"""

    pattern: str
    operations: Tuple[FileOperation, ...]
    mode: Literal["allow", "deny"]
    reason: str = ""


# 专为知识闭环引擎（data/llm_wiki）定制的三阶段存储治理规则：
# - /debug/** 允许完整读写与编辑
# - /gold/** 与 /release/** 强制只读，严禁 Agent 绕过组织流水线直接篡改
WIKI_THREE_STAGE_RULES: Tuple[PathAccessRule, ...] = (
    PathAccessRule(
        pattern="gold/*",
        operations=("write", "edit"),
        mode="deny",
        reason="知识库 'gold' 阶段为受保护只读区，禁止直接写入或编辑。",
    ),
    PathAccessRule(
        pattern="gold/**",
        operations=("write", "edit"),
        mode="deny",
        reason="知识库 'gold' 阶段为受保护只读区，禁止直接写入或编辑。",
    ),
    PathAccessRule(
        pattern="release/*",
        operations=("write", "edit"),
        mode="deny",
        reason="知识库 'release' 阶段为受保护只读区，禁止直接写入或编辑。",
    ),
    PathAccessRule(
        pattern="release/**",
        operations=("write", "edit"),
        mode="deny",
        reason="知识库 'release' 阶段为受保护只读区，禁止直接写入或编辑。",
    ),
)


class WorkspacePathGuard:
    """
    工作区路径安全守卫：
    1. 强制校验目标路径是否位于允许的 allowed_roots 白名单内（防路径穿越与符号链接逃逸）；
    2. 校验全局敏感文件黑名单（.env / *.pem / .git/**）；
    3. 校验自定义声明式 PathAccessRule（如三阶段知识库目录只读保护）。
    """

    def __init__(
        self,
        allowed_roots: Sequence[str | Path],
        *,
        rules: Sequence[PathAccessRule] = (),
        denied_patterns: Sequence[str] = DEFAULT_DENIED_PATTERNS,
    ) -> None:
        resolved_roots = [Path(r).resolve() for r in allowed_roots if str(r).strip()]
        if not resolved_roots:
            resolved_roots = [Path.cwd().resolve()]
        self._roots: Tuple[Path, ...] = tuple(resolved_roots)
        self._rules: Tuple[PathAccessRule, ...] = tuple(rules)
        self._denied_patterns: Tuple[str, ...] = tuple(denied_patterns)

    @property
    def primary_root(self) -> Path:
        return self._roots[0]

    def resolve_and_validate(
        self,
        raw_path: str,
        operation: FileOperation = "read",
    ) -> Path:
        """
        解析路径并执行全量权限校验：
        - 校验通过返回解析后的绝对 Path；
        - 越权或命中黑名单/只读规则时抛出 PermissionError。
        """
        cleaned = (raw_path or ".").strip()
        # 将虚拟根路径风格（如 "/debug/a.md"）映射至主工作区相对路径
        if cleaned.startswith("/") and not Path(cleaned).exists():
            cleaned = cleaned.lstrip("/") or "."

        candidate = Path(cleaned)
        if not candidate.is_absolute():
            candidate = self._roots[0] / candidate
        resolved = candidate.resolve()

        matched_root: Optional[Path] = None
        for root in self._roots:
            try:
                resolved.relative_to(root)
                matched_root = root
                break
            except ValueError:
                continue

        if matched_root is None:
            allowed_str = ", ".join(str(r) for r in self._roots)
            raise PermissionError(
                f"[SECURITY] 拒绝越权路径访问: '{raw_path}' 不在允许的工作区白名单内 ({allowed_str})"
            )

        rel_posix = resolved.relative_to(matched_root).as_posix()
        file_name = resolved.name

        # 1. 全局敏感文件黑名单校验
        for pattern in self._denied_patterns:
            if fnmatch.fnmatch(file_name, pattern) or fnmatch.fnmatch(rel_posix, pattern):
                raise PermissionError(
                    f"[SECURITY] 拒绝访问受保护敏感文件: '{rel_posix}' (命中安全规则 '{pattern}')"
                )

        # 2. 自定义声明式规则校验（优先匹配 deny 规则）
        for rule in self._rules:
            if operation not in rule.operations:
                continue
            if fnmatch.fnmatch(rel_posix, rule.pattern) or fnmatch.fnmatch(file_name, rule.pattern):
                if rule.mode == "deny":
                    detail = rule.reason or f"策略禁止对 '{rule.pattern}' 执行 '{operation}' 操作"
                    raise PermissionError(f"[SECURITY] {detail}")
                break

        return resolved
