"""日志切片数据契约（零领域依赖，仅使用标准库）。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Tuple


@dataclass(frozen=True)
class LogSlice:
    """单个日志切片：锚点名 + 1-based 行号跨度 + 渲染正文"""

    anchor: str
    start_line: int
    end_line: int
    text: str

    @property
    def line_span(self) -> str:
        return f"L{self.start_line}-L{self.end_line}"


@dataclass
class LogRecord:
    """L0 原子记录：首行 + 续行（堆栈帧、异常终点等）"""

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