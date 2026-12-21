"""日志切片子策略注册中心与 SPEC v1.1 原子事件（含带时间戳堆栈吸附）/签名聚类算子。"""
from __future__ import annotations

import importlib
import pkgutil
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, ClassVar, Dict, List, Optional, Sequence, Tuple

RawChunk = Tuple[str, int, int, str]
LogSliceStrategyFn = Callable[[List[str], str, Sequence[str], int], List[RawChunk]]

_RECORD_START_RE = re.compile(
    r"^(?:\[\d{4}[-/]\d{2}[-/]\d{2}[T\s]\d{2}:\d{2}:\d{2}[^\]]*\]|\d{4}[-/]\d{2}[-/]\d{2}[T\s]\d{2}:\d{2}:\d{2}(?:\.\d+)?)"
)
_TS_STRIP_RE = re.compile(
    r"^(?:\[[^\]]+\]\s*)+|^\d{4}[-/]\d{2}[-/]\d{2}[T\s]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?\s*(?:\|\s*)?"
)
_PARAM_STRIP_RE = re.compile(r"\b\d+\b|0x[0-9a-fA-F]+|'[^']+'|\"[^\"]+\"|(?:[A-Za-z]:)?(?:/[\w.\-*]+)+")
_STACK_FRAME_RE = re.compile(
    r"^(?:"
    r"\s+File \".*\", line \d+"
    r"|\s+#\d+\s+0x[0-9a-fA-F]+\s+in\s+"
    r"|(?:READ|WRITE) of size \d+|AddressSanitizer can not provide"
    r")"
)
_EXCEPTION_TAIL_RE = re.compile(r"^[A-Za-z_][\w.]*(?:Exception|Error|Exit):")

@dataclass
class LogRecord:
    line_no: int
    header: str
    continuations: List[Tuple[int, str]] = field(default_factory=list)

    @property
    def end_line(self) -> int:
        return self.continuations[-1][0] if self.continuations else self.line_no

    @property
    def full_text(self) -> str:
        if not self.continuations:
            return self.header
        return self.header + "\n" + "\n".join(txt for _, txt in self.continuations)

    def render(self, max_chars: int = 2600) -> str:
        all_lines = [f">>> {self.line_no}: {self.header}"] + [
            f"    {ln}: {txt}" for ln, txt in self.continuations
        ]
        out: List[str] = []
        total = 0
        for item in all_lines:
            if out and total + len(item) > max_chars:
                out.append(f"    ... (已截断，完整跨度 L{self.line_no}-L{self.end_line})")
                break
            out.append(item)
            total += len(item) + 1
        return "\n".join(out)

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
    """L4 去参数化错误签名（若为 Traceback 则合并异常终点行作为完整签名）"""
    body = _TS_STRIP_RE.sub("", rec.header).strip()
    if "Traceback (most recent call last):" in body and rec.continuations:
        tail = _TS_STRIP_RE.sub("", rec.continuations[-1][1]).strip()
        body = f"Traceback -> {tail}"
    return _PARAM_STRIP_RE.sub("<*>", body)[:130]

class LogSliceStrategyRegistry:
    _strategies: ClassVar[Dict[str, LogSliceStrategyFn]] = {}
    _discovered: ClassVar[bool] = False

    @classmethod
    def register(cls, name: str) -> Callable[[LogSliceStrategyFn], LogSliceStrategyFn]:
        def wrapper(fn: LogSliceStrategyFn) -> LogSliceStrategyFn:
            if name in cls._strategies and cls._strategies[name] is not fn:
                raise ValueError(f"日志子策略注册冲突：已存在名为 '{name}' 的策略")
            cls._strategies[name] = fn
            return fn

        return wrapper

    @classmethod
    def discover(cls) -> None:
        if cls._discovered:
            return
        pkg_dir = Path(__file__).resolve().parent
        for mod_info in pkgutil.iter_modules([str(pkg_dir)]):
            if not mod_info.name.startswith("_"):
                importlib.import_module(f"{__name__}.{mod_info.name}")
        cls._discovered = True

    @classmethod
    def resolve(cls, enabled_names: Optional[Sequence[str]] = None) -> List[LogSliceStrategyFn]:
        cls.discover()
        if enabled_names is not None:
            missing = [n for n in enabled_names if n not in cls._strategies]
            if missing:
                raise KeyError(f"未找到日志子策略: {missing}")
            return [cls._strategies[n] for n in enabled_names]
        return list(cls._strategies.values())
