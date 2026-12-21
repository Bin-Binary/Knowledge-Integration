"""L0 原子记录解析与 L4 签名归一化（纯函数，零领域依赖）。"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

from .models import LogRecord

_RECORD_START_RE = re.compile(
    r"^(?:\[\d{4}[-/]\d{2}[-/]\d{2}[T\s]\d{2}:\d{2}:\d{2}[^\]]*\]|\d{4}[-/]\d{2}[-/]\d{2}[T\s]\d{2}:\d{2}:\d{2}(?:\.\d+)?)"
)
_TS_STRIP_RE = re.compile(
    r"^(?:\[[^\]]+\]\s*)+|^\d{4}[-/]\d{2}[-/]\d{2}[T\s]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?\s*(?:\|\s*)?"
)
_PARAM_STRIP_RE = re.compile(
    r"(?<![A-Za-z_])0x[0-9a-fA-F]+"
    r"|(?<![A-Za-z_])\d+(?:\.\d+)?"
    r"|'[^']+'|\"[^\"]+\"|(?:[A-Za-z]:)?(?:/[\w.\-*]+)+"
)
_LEVEL_TRACE_PREFIX_RE = re.compile(r"^(?:[A-Z]+\s*\|\s*)?(?:\[[^\]]*\]\s*\|\s*)*")
_MODULE_PREFIX_RE = re.compile(r"^[\w.\-]+\s*\|\s*")
_SIGNATURE_MAX_CHARS = 160
_STACK_FRAME_RE = re.compile(
    r"^(?:"
    r"\s+File \".*\", line \d+"
    r"|\s+#\d+\s+0x[0-9a-fA-F]+\s+in\s+"
    r"|(?:READ|WRITE) of size \d+|AddressSanitizer can not provide"
    r")"
)
_EXCEPTION_TAIL_RE = re.compile(r"^[A-Za-z_][\w.]*(?:Exception|Error|Exit):")


def parse_atomic_records(lines: List[str]) -> Tuple[List[LogRecord], Dict[str, Any]]:
    """L0 原子记录与堆栈续行拆分（支持剥离时间戳后识别 Python/ASAN 堆栈帧）"""
    records: List[LogRecord] = []
    unique_headers = set()
    in_traceback = False

    for idx, raw in enumerate(lines, 1):
        body = _TS_STRIP_RE.sub("", raw)
        is_timestamped = bool(_RECORD_START_RE.match(raw))
        is_continuation = (not is_timestamped and bool(records)) or (
            bool(records)
            and (
                bool(_STACK_FRAME_RE.match(body))
                or (in_traceback and bool(_EXCEPTION_TAIL_RE.match(body.strip())))
            )
        )
        if is_continuation:
            records[-1].continuations.append((idx, raw))
            if _EXCEPTION_TAIL_RE.match(body.strip()):
                in_traceback = False
        else:
            records.append(LogRecord(line_no=idx, header=raw))
            unique_headers.add(body.strip())
            in_traceback = "Traceback (most recent call last):" in body

    total_lines = len(lines)
    rec_count = len(records)
    cont_count = max(0, total_lines - rec_count)
    stats = {
        "total_lines": total_lines,
        "record_lines": rec_count,
        "continuation_lines": cont_count,
        "continuation_ratio": f"{(cont_count / max(1, total_lines)):.1%}",
        "unique_records": len(unique_headers),
        "duplication_factor": round(rec_count / max(1, len(unique_headers)), 2),
    }
    return records, stats


def normalize_signature(rec: LogRecord) -> str:
    """L4 去参数化错误签名（若为 Traceback 则合并异常终点行作为完整签名）

    必须先剥离「日志级别 | [trace_id] | [session] | 模块路径」这段固定前缀：
    1) trace_id / session_id 是每次运行都变的噪音，留在签名里会让同一缺陷被切成
       多个签名，异常收敛失效；
    2) 该前缀约占 80 字符，不剥离会把签名长度上限吃掉，真正有区分度的异常类名
       与工具名被截断（表现为 `error=[Fil`、`Tool FAILED: k` 这类残句）。
    """
    body = _TS_STRIP_RE.sub("", rec.header).strip()
    if "Traceback (most recent call last):" in body and rec.continuations:
        tail = _TS_STRIP_RE.sub("", rec.continuations[-1][1]).strip()
        body = f"Traceback -> {tail}"
    body = _LEVEL_TRACE_PREFIX_RE.sub("", body)
    body = _MODULE_PREFIX_RE.sub("", body)
    return _PARAM_STRIP_RE.sub("<*>", body)[:_SIGNATURE_MAX_CHARS]