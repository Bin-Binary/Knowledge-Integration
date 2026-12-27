"""Stage 0 投料切分：异构源 ➔ RawUnit。只做删除式去噪，产物仍是逐字原文的子集（绝不泛化）。

RawUnit 不携带源类型：kind 由 land_batch 按批指定。
"""
import re
from typing import Iterable, Mapping

from ..schemas.instance import RawUnit

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
LOG_PREFIX_RE = re.compile(r"^(?:[A-Z]+\s+)?\[?[\d/\-:. TZ]+\]?\s*")  # 可选日志级别 + 时间戳前缀
FENCE_RE = re.compile(r"```.*?```|~~~.*?~~~", re.S)
TABLE_ROW_RE = re.compile(r"^\s*\|.*\|\s*$")
HEADING_RE = re.compile(r"^(#{1,4})\s+(.*)$")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[。！？!?；;])\s*|(?<=\.)\s+(?=[A-Z][a-z])|\n+")
LOG_LITERAL_RE = re.compile(
    r"""log(?:ger)?\.(?:debug|info|warn(?:ing)?|error|critical)\(\s*["'](.+?)["']"""
)
HEADING_WEIGHTS = (50.0, 25.0, 15.0, 4.0)  # 标题层级 1–4 的位置权重；正文为 1.0
CONFIG_KEYS = ("code", "error", "description", "message", "reason", "status")
CONFIG_FIELDS = 3


def clean_log_line(line: str) -> str:
    """剥离 ANSI 转义与时间戳前缀，其余逐字保留。"""
    return LOG_PREFIX_RE.sub("", ANSI_RE.sub("", line), count=1).strip()


def units_from_log(lines: Iterable[str], start_line: int = 1, template_freq: Mapping[str, int] | None = None):
    """一行一单元；template_id 与模板频次来自上游 Drain3 聚合（可选，缺省 freq=1）。"""
    units = []
    for offset, raw in enumerate(lines):
        text = clean_log_line(raw)
        if not text:
            continue
        hits = [t for t in (template_freq or {}) if t and t in text]
        template_id = hits[0] if hits else None
        freq = template_freq.get(template_id, 1) if template_id else 1
        units.append(RawUnit(text, start_line + offset, template_id=template_id, freq=freq))
    return units


def units_from_doc(text: str) -> list[RawUnit]:
    """剔除代码块/表格噪声 ➔ 按标题层级与句子切分 ➔ 位置赋权。行号保持与原文对齐。"""
    units, weight = [], 1.0
    for line_no, line in enumerate(_drop_fences(text).split("\n"), 1):
        heading = HEADING_RE.match(line)
        if heading:
            weight, line = HEADING_WEIGHTS[len(heading.group(1)) - 1], heading.group(2)
        if TABLE_ROW_RE.match(line):
            continue
        for sent_idx, sentence in enumerate(s for s in SENTENCE_SPLIT_RE.split(line) if s.strip()):
            units.append(RawUnit(sentence.strip(), line_no, sent_idx, weight=weight))
    return units


def _drop_fences(text: str) -> str:
    return FENCE_RE.sub(lambda m: "\n" * m.group(0).count("\n"), text)


def units_from_config(data: Mapping, start_line: int = 1) -> list[RawUnit]:
    """扁平化提取 code / error / description 类键值对，拼成描述句。"""
    units = []
    for line_no, entry in enumerate(data.values(), start_line):
        if isinstance(entry, Mapping):
            fields = [f"{k}: {entry[k]}" for k in CONFIG_KEYS if k in entry][:CONFIG_FIELDS]
            if fields:
                units.append(RawUnit(", ".join(fields), line_no))
    return units


def units_from_code(source: str, start_line: int = 1) -> list[RawUnit]:
    """只提取 logger 调用里的字符串字面量，其余代码不入库。"""
    return [RawUnit(f"log: {message}", start_line + n)
            for n, message in enumerate(LOG_LITERAL_RE.findall(source))]
