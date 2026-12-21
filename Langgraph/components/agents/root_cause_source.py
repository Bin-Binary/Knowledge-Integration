# /components/agents/root_cause_source.py
"""根因定位日志来源解析：统一处理正文直传 / 工作区路径 / 用户画像三种入口。

设计要点：
- 路径入口一律做工作区边界校验，越界或读取失败静默降级，绝不抛给上层图节点；
- 正文入口做日志形态守卫，避免把纯指令句（如「帮我定位根因」）误当日志分析。
"""
from __future__ import annotations

import hashlib
import logging
import re
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from schemas import RouteContext

logger = logging.getLogger(__name__)

MIN_LOG_LENGTH = 200
LOG_FILE_SUFFIXES = (".log", ".txt", ".out", ".err", ".trace")

_LOG_TOKEN_RE = re.compile(
    r"(?i)(?:"
    r"(?:^|[\s\[\(:])(?:ERROR|FATAL|CRITICAL|SEVERE|WARNING|INFO)\b"
    r"|\b(?:failed|failure|exception|traceback|undefined reference|segmentation fault"
    r"|compilation terminated|no matching distribution|exit code|exit status|timeout)\b"
    r")"
)


def looks_like_log(text: str) -> bool:
    """日志形态守卫：多行 / 长文本 / 命中日志关键词三者任一即视为日志正文"""
    stripped = text.strip()
    if not stripped:
        return False
    if "\n" in stripped or len(stripped) >= MIN_LOG_LENGTH:
        return True
    return bool(_LOG_TOKEN_RE.search(stripped))


def is_path_token(token: str) -> bool:
    """路径形态判定：单行无空白，且带日志后缀或路径分隔符"""
    stripped = token.strip()
    if not stripped or len(stripped) >= 500:
        return False
    if any(ch.isspace() for ch in stripped):
        return False
    if "\n" in stripped:
        return False
    return stripped.lower().endswith(LOG_FILE_SUFFIXES) or ("/" in stripped or "\\" in stripped)


def read_workspace_log(token: str, workspace_root: Path) -> Optional[Tuple[str, str]]:
    """工作区受限读取：越界路径 / 非文件 / 编码不兼容一律返回 None 交由上层降级"""
    target = Path(token)
    resolved = (target if target.is_absolute() else workspace_root / target).resolve()
    if resolved != workspace_root and workspace_root not in resolved.parents:
        logger.warning("[RootCauseSource] 拒绝越界日志路径: %s", token)
        return None
    if not resolved.is_file():
        return None
    try:
        return resolved.read_text(encoding="utf-8"), resolved.name
    except (OSError, UnicodeDecodeError) as exc:
        logger.warning("[RootCauseSource] 日志读取失败 %s: %s", resolved, exc)
        return None


def _as_body(value: Any, workspace_root: Path, default_name: str) -> Optional[Tuple[str, str]]:
    """把单个候选值解析为 (正文, 日志名)：路径形态先读盘，读不到则放弃该候选

    注意：路径形态读取失败必须返回 None（继续尝试后续候选），绝不能把路径字符串
    本身当作日志正文，否则 `string.log` 这类找不到的相对路径会被日志形态守卫拦下，
    最终只回一句泛泛的澄清话术，用户无从知道是路径没找到。
    """
    if not isinstance(value, str) or not value.strip():
        return None
    token = value.strip()
    if is_path_token(token):
        return read_workspace_log(token, workspace_root)
    return value, default_name


_PATH_TOKEN_RE = re.compile(r"[^\s\"'`（）：:，,]+\.(?:log|txt|out|err|trace)", re.IGNORECASE)


def missing_source_hint(
    params: Dict[str, Any],
    context: RouteContext,
    workspace_root: Path,
) -> str:
    """日志缺失归因：把「哪个路径没找到」翻译成可执行的下一步提示"""
    candidates = [params.get(key) for key in ("log_path", "log_file", "raw_arg", "raw_log", "log")]
    candidates.append(context.current_input)
    for value in candidates:
        if not isinstance(value, str) or not value.strip():
            continue
        token = value.strip()
        hits = [token] if is_path_token(token) else _PATH_TOKEN_RE.findall(token)
        for hit in hits:
            if not is_path_token(hit) or read_workspace_log(hit, workspace_root) is not None:
                continue
            return (
                f"你指定的日志路径 `{hit}` 在 Agent 工作区内不存在或不可读"
                f"（工作区根目录: `{workspace_root}`）。"
                "请改用相对工作区的路径（例如 `data/logs/sessions/xxx.log`），或直接粘贴日志正文。"
            )
    return ""


def resolve_log_source(
    params: Dict[str, Any],
    context: RouteContext,
    workspace_root: Path,
) -> Tuple[str, str]:
    """日志来源优先级：显式路径槽位 > 正文槽位 > 用户画像 > 会话原始输入"""
    explicit_path = params.get("log_path") or params.get("log_file")
    if isinstance(explicit_path, str) and explicit_path.strip():
        loaded = read_workspace_log(explicit_path.strip(), workspace_root)
        if loaded is not None:
            return loaded

    inline_name = str(params.get("log_name") or "inline_session.log")
    for key in ("raw_log", "raw_arg", "log", "user_message"):
        body = _as_body(params.get(key), workspace_root, inline_name)
        if body is not None:
            return body

    profile = context.user_profile or {}
    for key in ("log_path", "raw_log"):
        body = _as_body(profile.get(key), workspace_root, "profile_session.log")
        if body is not None:
            return body

    body = _as_body(context.current_input, workspace_root, "inline_session.log")
    return body if body is not None else ("", "inline_session.log")


def incident_id_of(params: Dict[str, Any], raw_log: str) -> str:
    """显式传入优先，否则按日志内容指纹生成稳定 ID，保证同日志可复现同一实例"""
    explicit = params.get("incident_id")
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()
    digest = hashlib.md5((raw_log or "").encode("utf-8")).hexdigest()[:8].upper()
    return f"INC-{digest}"