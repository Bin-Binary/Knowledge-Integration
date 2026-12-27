"""标识派生：全局 join key 全部由内容确定性计算，同批重跑恒得同主键。"""
import hashlib
import json

from .errors import SchemaError
from .schemas.spans import Span

_DIGEST_LENGTH = 16


def digest(*parts) -> str:
    body = json.dumps(parts, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:_DIGEST_LENGTH]


def compute_source_id(cleaned_body: str) -> str:
    """批主键 = sha256(清洗后语料批次)，即实例文件名。"""
    return digest(cleaned_body)


def unit_anno_id(sid: str, line_no: int, sent_idx: int) -> str:
    """未绑定单元的主键：不含目标词。"""
    return digest(sid, line_no, sent_idx)


def bound_anno_id(sid: str, line_no: int, sent_idx: int, spans: tuple[Span, ...]) -> str:
    """绑定记录主键：加入目标词跨度，一句多目标互不撞键。"""
    if not spans:
        raise SchemaError("绑定记录必须带目标词跨度")
    return digest(sid, line_no, sent_idx, [list(span) for span in spans])


def raw_sha256(raw_body: str) -> str:
    """原始投料不落盘，仅留指纹供事后审计清洗是否失真。"""
    return hashlib.sha256(raw_body.encode("utf-8")).hexdigest()
