# /infra/llm/strategies/chunked_structured.py
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Dict, List, Optional, Tuple, Type, get_args, get_origin

from pydantic import BaseModel, Field, create_model

from infra.exceptions import StructuredOutputError
from infra.llm.protocols import ModelRecoveryContext
from infra.llm.registry import ModelRecoveryRegistry
from infra.llm.strategies._truncation_utils import (
    append_instruction_to_messages,
    is_truncation_error,
)
from infra.llm.strategies.output_healers import try_heal_structured_output

logger = logging.getLogger(__name__)


def _find_splittable_list_field(schema: Type[BaseModel]) -> Optional[Tuple[str, Type[BaseModel]]]:
    """自动探测 Schema 中第一个 List[BaseModel] 类型的字段（如 protocols: List[ProtocolSpec]）"""
    for field_name, field_info in schema.model_fields.items():
        ann = field_info.annotation
        if get_origin(ann) in (list, List):
            args = get_args(ann)
            if args and isinstance(args[0], type) and issubclass(args[0], BaseModel):
                return field_name, args[0]
    return None


@ModelRecoveryRegistry.register("chunked_structured_fallback")
class ChunkedStructuredFallbackStrategy:
    """恢复策略：针对超长结构化输出截断，降级为『大纲提取 + 列表分片流式增量生成』"""

    def __init__(self, chunk_size: int = 3, max_concurrency: int = 3) -> None:
        self._chunk_size = chunk_size
        self._max_concurrency = max_concurrency

    @property
    def name(self) -> str:
        return "chunked_structured_fallback"

    def can_handle(self, ctx: ModelRecoveryContext) -> bool:
        if ctx.scene != "structured_output" or ctx.primary_model is None or ctx.schema is None:
            return False
        if not (isinstance(ctx.schema, type) and issubclass(ctx.schema, BaseModel)):
            return False
        if _find_splittable_list_field(ctx.schema) is None:
            return False
        return is_truncation_error(ctx.last_error)

    async def recover(self, ctx: ModelRecoveryContext) -> Any:
        assert ctx.schema is not None and ctx.primary_model is not None
        schema: Type[BaseModel] = ctx.schema
        split_info = _find_splittable_list_field(schema)
        assert split_info is not None
        list_field_name, item_model = split_info

        logger.warning(
            "[Resilience:%s] 检测到大型结构化输出截断，启动列表分片增量降级 (字段=%s, 每批=%d)...",
            ctx.scene,
            list_field_name,
            self._chunk_size,
        )

        # 阶段 1：提取骨架大纲（顶层字段 + 列表项唯一标识清单）
        outline_obj = await self._generate_outline(ctx, schema, list_field_name)
        item_keys: List[str] = getattr(outline_obj, list_field_name, [])

        if not item_keys:
            raise StructuredOutputError(
                message=f"Chunked fallback outline phase returned empty list for '{list_field_name}'",
                schema_name=schema.__name__,
            )

        logger.info(
            "[Resilience:%s] 骨架提取成功，共识别 %d 个待生成项，开始分片流式拉取...",
            ctx.scene,
            len(item_keys),
        )

        # 阶段 2：按 chunk_size 切分并并发流式拉取每批详情
        chunks = [
            item_keys[i : i + self._chunk_size]
            for i in range(0, len(item_keys), self._chunk_size)
        ]
        semaphore = asyncio.Semaphore(self._max_concurrency)

        async def _bounded_fetch(batch_idx: int, batch_keys: List[str]) -> List[BaseModel]:
            async with semaphore:
                return await self._generate_chunk_items(
                    ctx=ctx,
                    list_field_name=list_field_name,
                    item_model=item_model,
                    batch_keys=batch_keys,
                    batch_idx=batch_idx,
                    total_batches=len(chunks),
                )

        batch_results = await asyncio.gather(
            *(_bounded_fetch(idx, batch) for idx, batch in enumerate(chunks, start=1))
        )

        # 阶段 3：组装为原始强类型 Schema 实例
        all_items: List[BaseModel] = [item for batch in batch_results for item in batch]
        merged_payload = outline_obj.model_dump()
        merged_payload[list_field_name] = [item.model_dump() for item in all_items]

        final_instance = schema.model_validate(merged_payload)
        if (ctx.structured_kwargs or {}).get("include_raw"):
            return {"raw": None, "parsed": final_instance, "parsing_error": None}
        return final_instance

    async def _generate_outline(
        self,
        ctx: ModelRecoveryContext,
        schema: Type[BaseModel],
        list_field_name: str,
    ) -> BaseModel:
        dynamic_fields: Dict[str, Any] = {}
        for name, info in schema.model_fields.items():
            if name == list_field_name:
                dynamic_fields[name] = (
                    List[str],
                    Field(
                        ...,
                        description=(
                            f"列出所有需要生成的 `{list_field_name}` 条目的完整名称/唯一标识清单（仅输出名称字符串列表，不要展开详细字段）。"
                        ),
                    ),
                )
            else:
                dynamic_fields[name] = (info.annotation, info)

        OutlineSchema = create_model(f"{schema.__name__}Outline", **dynamic_fields)
        instruction = (
            f"【输出精简规划指令】由于单次输出长度受限，请先规划整体结构："
            f"正常填写除 `{list_field_name}` 以外的顶层字段；"
            f"对于 `{list_field_name}` 字段，**仅按顺序列出所有条目的唯一名称/标题字符串数组**，严禁展开内部详细定义。"
        )
        msgs = append_instruction_to_messages(ctx.messages, instruction)
        return await self._stream_and_parse(ctx, msgs, OutlineSchema)

    async def _generate_chunk_items(
        self,
        ctx: ModelRecoveryContext,
        list_field_name: str,
        item_model: Type[BaseModel],
        batch_keys: List[str],
        batch_idx: int,
        total_batches: int,
    ) -> List[BaseModel]:
        ChunkSchema = create_model(
            f"{item_model.__name__}Batch",
            items=(
                List[item_model],  # type: ignore[valid-type]
                Field(..., description="仅包含指定目标条目的完整结构化定义列表"),
            ),
        )
        keys_json = json.dumps(batch_keys, ensure_ascii=False)
        instruction = (
            f"【分片增量生成指令 - 第 {batch_idx}/{total_batches} 批】\n"
            f"请仅针对以下指定的 {len(batch_keys)} 个 `{list_field_name}` 条目生成完整、详尽的结构化定义：\n"
            f"{keys_json}\n"
            f"要求：\n"
            f"1. 严格按照上述列表顺序输出，不多不少，仅输出这 {len(batch_keys)} 项；\n"
            f"2. 每一项的内部字段必须完整详尽，不要省略。"
        )
        msgs = append_instruction_to_messages(ctx.messages, instruction)
        batch_obj = await self._stream_and_parse(ctx, msgs, ChunkSchema)
        return batch_obj.items  # type: ignore[attr-defined]

    async def _stream_and_parse(
        self,
        ctx: ModelRecoveryContext,
        messages: Any,
        target_schema: Type[BaseModel],
    ) -> BaseModel:
        """底层走 astream 流式聚合 + Schema 注入 + L1 本地自愈，规避网关整包截断"""
        assert ctx.primary_model is not None
        schema_json = json.dumps(target_schema.model_json_schema(), ensure_ascii=False)
        schema_prompt = (
            "\n\n请严格按照以下 JSON Schema 输出合法的 JSON 对象（不要包含 Markdown 代码块或任何解释性文字）：\n"
            f"{schema_json}"
        )
        final_msgs = append_instruction_to_messages(messages, schema_prompt)

        safe_kwargs = {
            k: v
            for k, v in ctx.kwargs.items()
            if k not in ("response_format", "method", "include_raw")
        }

        chunks: List[str] = []
        async for chunk in ctx.primary_model.astream(final_msgs, **safe_kwargs):
            if getattr(chunk, "content", None):
                chunks.append(str(chunk.content))
        raw_text = "".join(chunks)

        healed = try_heal_structured_output(raw_text, target_schema)
        if healed is None:
            raise StructuredOutputError(
                message=f"Chunked streaming parse failed for {target_schema.__name__}",
                raw_output=raw_text,
                schema_name=target_schema.__name__,
            )
        return healed
