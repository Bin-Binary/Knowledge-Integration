# /components/agents/root_cause_source.py
"""根因定位日志来源解析：统一处理工作区相对路径拼接与日志正文提取。"""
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

# 兼容中文前缀粘连（如“定位download/erro-logs/xxx.log记录的问题根因”）
_PATH_TOKEN_RE = re.compile(
    r"[A-Za-z0-9_./\\-]+\.(?:log|txt|out|err|trace)", re.IGNORECASE
)


def looks_like_log(text: str) -> bool:
    """日志形态守卫：多行 / 长文本 / 命中日志关键词三者任一即视为日志正文"""
    stripped = text.strip()
    if not stripped:
        return False
    if "\n" in stripped or len(stripped) >= MIN_LOG_LENGTH:
        return True
    return bool(_LOG_TOKEN_RE.search(stripped))


def resolve_workspace_file(token: str, workspace_root: Optional[Path]) -> Optional[Path]:
    """将前端相对路径与自注册 workspace_root 拼接并做越界校验"""
    target = Path(token.strip())
    if workspace_root is not None:
        root = Path(workspace_root).resolve()
        resolved = (target if target.is_absolute() else root / target).resolve()
        if resolved != root and root not in resolved.parents:
            logger.warning("[RootCauseSource] 拒绝越界日志路径: %s", token)
            return None
    else:
        resolved = target.resolve()

    return resolved if resolved.is_file() else None


def resolve_log_target(
    params: Dict[str, Any],
    context: RouteContext,
    workspace_root: Optional[Path] = None,
) -> Tuple[Optional[Path], str, str]:
    """解析输入来源，返回 (工作区文件路径或None, 原始日志正文或空串, 日志文件名)。"""
    # 1. 显式路径槽位优先
    explicit_path = params.get("log_path") or params.get("log_file") or params.get("uri")
    if isinstance(explicit_path, str) and explicit_path.strip():
        file_path = resolve_workspace_file(explicit_path, workspace_root)
        if file_path is not None:
            return file_path, "", file_path.name

    # 2. 扫描参数与原始输入（适配 `/root_cause_diagnosis 定位download/erro-logs/xxx.log记录的问题根因`）
    inline_name = str(params.get("log_name") or "inline_session.log")
    candidates = [
        params.get("raw_log"),
        params.get("raw_arg"),
        params.get("log"),
        params.get("user_message"),
        (context.user_profile or {}).get("log_path"),
        (context.user_profile or {}).get("raw_log"),
        context.current_input,
    ]
    for raw_val in candidates:
        if not isinstance(raw_val, str) or not raw_val.strip():
            continue
        text = raw_val.strip()
        for prefix in ("/root_cause_diagnosis", "/diagnose"):
            if text.startswith(prefix):
                text = text[len(prefix) :].strip()
                break

        # 优先抽取嵌套在自然语言中的相对/绝对日志路径
        for hit in _PATH_TOKEN_RE.findall(text):
            file_path = resolve_workspace_file(hit, workspace_root)
            if file_path is not None:
                return file_path, "", file_path.name

        # 其次判定是否为直接粘贴的日志正文
        if looks_like_log(text):
            return None, text, inline_name

    return None, "", inline_name

def incident_id_of(params: Dict[str, Any], seed_text: str) -> str:
    """显式传入优先，否则按日志指纹生成稳定 ID，保证同日志可复现同一实例"""
    explicit = params.get("incident_id")
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()
    digest = hashlib.md5((seed_text or "").encode("utf-8")).hexdigest()[:8].upper()
    return f"INC-{digest}"
