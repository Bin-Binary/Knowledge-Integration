# /components/internal_knowledge/schemas/instance.py
"""实例层数据契约（唯一逐字事实源）：instances/<source_info_id>.jsonl 一行一条。

三条不变量（违反即投影漂移）：
- I1 实例层是逐字标注事实的**唯一事实源**，链接层 `annotations[]` 只是其派生投影；
- I2 占位符（`<URL>` / `<NUM>` / `<*>`）只允许出现在链接层投影，实例层 `text_raw` 严禁出现；
- I3 链接层每个 `(lu, frame_name)` 只保留代表样本，全集留在实例层。

文件级约束：文件名即 `source_info_id` 外键，行内**不重复写**该字段。
"""
from __future__ import annotations

import re
from typing import Any, List, Optional

from pydantic import Field, model_validator

from components.internal_knowledge.schemas.frame import FRAME_NAME_PATTERN
from components.internal_knowledge.schemas.lex_unit import LU_NAME_PATTERN
from schemas.base import DocumentedEnum, ImmutableSchema

PLACEHOLDER_PATTERN = re.compile(r"<(?:URL|NUM|STR|IP|PATH|ID|TS|HEX|DURATION|\*)>")
DEFAULT_MAX_ANNOTATIONS_PER_LU = 20


class BindStatus(DocumentedEnum):
    """实例绑定四态：与场景层 `status`（draft/verified）不同名、不共用，避免污染护栏误读"""

    CREATED = ("Created", "初始", "阶段一清洗落盘，lu / frame_name / labels 尚未绑定")
    IN_PROGRESS = ("In_Progress", "处理中", "阶段二语义建模进行中，框架与词元候选待定")
    FINISHED_INITIAL = (
        "Finished_Initial",
        "初填完成",
        "阶段三回填写入 lu / frame_name / labels，等待闸门双校验",
    )
    VERIFIED = (
        "Verified",
        "已复核",
        "通过参数密度与跨框架收敛双闸门，可被激活层直接消费",
    )


class SpanLabel(ImmutableSchema):
    """字符偏移跨度标签：`lu` 为触发词锚点，`fe` 为框架元素槽位，二者互斥且必居其一"""

    span_text: str = Field(..., min_length=1, description="跨度原文切片，必须与 text_raw 逐字一致")
    start: int = Field(..., ge=0, description="起始字符偏移（含）")
    end: int = Field(..., ge=0, description="结束字符偏移（不含）")
    lu: Optional[str] = Field(
        default=None, pattern=LU_NAME_PATTERN, description="触发词锚点：归一化词元主键"
    )
    fe: Optional[str] = Field(
        default=None, pattern=FRAME_NAME_PATTERN, description="框架元素槽位名（FrameElement.name）"
    )

    @model_validator(mode="after")
    def _validate_span_shape(self) -> "SpanLabel":
        if (self.lu is None) == (self.fe is None):
            raise ValueError("SpanLabel 必须且仅能声明 lu（触发词）或 fe（框架元素）之一")
        if self.end <= self.start:
            raise ValueError("SpanLabel 的 end 必须大于 start")
        if PLACEHOLDER_PATTERN.search(self.span_text):
            raise ValueError(
                f"SpanLabel 的 span_text 含占位符 '{self.span_text}'，违反 I2（实例层必须逐字原文）"
            )
        return self

    def matches(self, text: str) -> bool:
        """C5 逐字复核：text[start:end] 必须与 span_text 完全一致"""
        return text[self.start : self.end] == self.span_text


class InstanceRecord(ImmutableSchema):
    """单条标注实例：逐字原文 + 精确字符偏移，闸门逐字复核的唯一依据"""

    anno_id: str = Field(..., min_length=1, description="全局 join key，被链接层双向引用")
    lu: Optional[str] = Field(
        default=None, pattern=LU_NAME_PATTERN, description="链接层词元外键（Created 态可为空）"
    )
    frame_name: Optional[str] = Field(
        default=None, pattern=FRAME_NAME_PATTERN, description="场景层框架外键（须 ∈ bound_frames）"
    )
    bind_status: BindStatus = Field(
        default=BindStatus.CREATED, description="绑定四态（与场景层 status 不共用）"
    )
    text_raw: str = Field(..., min_length=1, description="逐字原文行（严禁含占位符，见 I2）")
    line_no: int = Field(..., ge=1, description="原始切片正文行号锚点（与 source_info_id 构成句柄）")
    template_id: Optional[str] = Field(default=None, description="上游 Drain3 模板 ID（仅回溯用）")
    freq: int = Field(default=0, ge=0, description="模板聚合频次（不是本条出现次数）")
    weight: float = Field(default=1.0, ge=0.0, description="排序权重（来自 DistilledUnit.weight）")
    target: Optional[SpanLabel] = Field(default=None, description="触发词跨度（支持分离式短语词元）")
    labels: List[SpanLabel] = Field(default_factory=list, description="FE 层跨度集合")

    @model_validator(mode="after")
    def _validate_verbatim_and_binding(self) -> "InstanceRecord":
        if PLACEHOLDER_PATTERN.search(self.text_raw):
            raise ValueError(
                f"实例 '{self.anno_id}' 的 text_raw 含占位符，违反 I2（占位符只允许出现在链接层投影）"
            )
        spans: List[SpanLabel] = list(self.labels)
        if self.target is not None:
            if self.target.fe is not None:
                raise ValueError(f"实例 '{self.anno_id}' 的 target 只能是触发词跨度（lu），不得为 fe")
            spans.append(self.target)
        for span in spans:
            if not span.matches(self.text_raw):
                raise ValueError(
                    f"实例 '{self.anno_id}' 的跨度 [{span.start}, {span.end}) 与 text_raw 不逐字一致"
                    f"（期望 '{span.span_text}'，实得 '{self.text_raw[span.start : span.end]}'），违反 C5"
                )
        if self.bind_status is BindStatus.VERIFIED:
            if self.lu is None or self.frame_name is None or self.target is None:
                raise ValueError(
                    f"实例 '{self.anno_id}' 标记 Verified 时必须已绑定 lu / frame_name / target"
                )
        if self.lu is not None and self.target is not None and self.target.lu != self.lu:
            raise ValueError(f"实例 '{self.anno_id}' 的 target.lu 与行级 lu 不一致")
        return self

    def is_verbatim_consistent(self) -> bool:
        """C5 自检：所有跨度与 text_raw 逐字一致"""
        spans = ([self.target] if self.target is not None else []) + list(self.labels)
        return all(span.matches(self.text_raw) for span in spans)


def parse_instance_line(line: str) -> Any:
    """单行 JSONL ➔ InstanceRecord（空白行返回 None，损坏行抛 ValueError 交由上层登记）"""
    text = line.strip()
    if not text:
        return None
    return InstanceRecord.model_validate_json(text)


def render_instance_line(record: InstanceRecord) -> str:
    """InstanceRecord ➔ 紧凑单行 JSON（JSON Lines 落盘形态）"""
    return record.model_dump_json(exclude_none=True)