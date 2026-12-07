# infra/backends/encoding_fallback.py
from __future__ import annotations

import fnmatch
import re
from pathlib import Path
from typing import Optional

from deepagents.backends.protocol import GrepMatch, ReadResult


def fallback_read_utf8(target: Path, file_path: str, offset: int = 0, limit: int = 2000) -> ReadResult:
    """遇到 Windows GBK / 非标准 UTF-8 混合编码文件时，容错解码并构造兼容 ReadResult"""
    try:
        raw_text = target.read_text(encoding="utf-8", errors="replace")
        all_lines = raw_text.splitlines()
        sliced = all_lines[offset : offset + limit]
        numbered = "\n".join(f"{idx + offset + 1:6d}\t{line}" for idx, line in enumerate(sliced))
        header = f"@@ lines {offset + 1}-{offset + len(sliced)} of {len(all_lines)} @@"
        formatted = f"{header}\n{numbered}"

        try:
            return ReadResult(formatted)  # type: ignore[arg-type]
        except TypeError:
            fields = getattr(ReadResult, "__dataclass_fields__", None) or getattr(ReadResult, "model_fields", {})
            for key in ("content", "output", "text"):
                if key in fields:
                    return ReadResult(**{key: formatted})  # type: ignore[arg-type]
            return ReadResult(error=f"[UTF-8 Fallback Read]\n{formatted}")
    except Exception as exc:
        return ReadResult(error=f"Failed to read '{file_path}': {exc}")


def fallback_grep_utf8(
    base: Path,
    clean_cwd: Path,
    pattern: str,
    glob: Optional[str] = None,
    max_matches: int = 500,
) -> list[GrepMatch] | str:
    """遇到非 UTF-8 文件导致原生 grep_raw 崩溃时，降级为纯 Python errors='replace' 全仓正则检索"""
    try:
        regex = re.compile(pattern)
        matches: list[GrepMatch] = []
        files = [base] if base.is_file() else [p for p in base.rglob("*") if p.is_file()]

        for fp in files:
            if ".git" in fp.parts:
                continue
            if glob and not fnmatch.fnmatch(fp.name, glob):
                continue
            clean_fp = Path(str(fp)[4:]) if str(fp).startswith("\\\\?\\") else fp
            rel_vpath = "/" + clean_fp.relative_to(clean_cwd).as_posix()
            text = fp.read_text(encoding="utf-8", errors="replace")
            for line_no, line in enumerate(text.splitlines(), start=1):
                if regex.search(line):
                    matches.append(GrepMatch(path=rel_vpath, line=line_no, text=line))
                    if len(matches) >= max_matches:
                        return matches
        return matches
    except Exception as exc:
        return f"Grep search failed: {exc}"
