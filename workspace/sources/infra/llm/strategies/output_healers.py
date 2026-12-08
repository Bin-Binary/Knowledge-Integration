# infra/llm/strategies/output_healers.py
from __future__ import annotations

import json
import re
from typing import Any, Dict, Optional, Type, TypeVar

from langchain_core.runnables import RunnableLambda
from pydantic import BaseModel

from infra.exceptions import StructuredOutputError
from infra.llm.protocols import OutputPostProcessorProtocol

T = TypeVar("T", bound=BaseModel)
_MARKDOWN_JSON_RE = re.compile(r"```(?:json)?\s*([\s\(\S\)]*?)\s*```", re.IGNORECASE)


def try_heal_structured_output(raw_text: Optional[str], schema: Type[T]) -> Optional[T]:
    """零延迟 L1 本地结构化格式清洗：剥离 <think> 推理标签、Markdown 代码块及前后杂音"""
    if not raw_text or not isinstance(raw_text, str):
        return None
    text = raw_text.split("</think>", 1)[-1] if "</think>" in raw_text else raw_text
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip()).strip()

    candidates: list[str] = []
    if md := _MARKDOWN_JSON_RE.search(text):
        candidates.append(md.group(1).strip())

    end_idx = text.rfind("}")
    if end_idx != -1:
        start_idx = text.find("{")
        while start_idx != -1 and start_idx < end_idx:
            cand = text[start_idx : end_idx + 1].strip()
            if cand not in candidates:
                candidates.append(cand)
            start_idx = text.find("{", start_idx + 1)

    for cand in candidates:
        try:
            return schema.model_validate(json.loads(cand))
        except Exception:
            continue
    return None


class L1StructuredJsonHealer(OutputPostProcessorProtocol):
    """输出后置插件：在触发备用模型容灾前，优先执行 0ms 本地格式清洗"""

    def wrap_structured_chain(
        self, chain: Any, schema: Any, *, include_raw: bool = False
    ) -> Any:
        def _heal_or_raise(res: Dict[str, Any]) -> Any:
            if res.get("parsing_error") is None and res.get("parsed") is not None:
                return res if include_raw else res["parsed"]

            raw_msg = res.get("raw")
            raw_text = getattr(raw_msg, "content", None) if raw_msg is not None else None
            if (healed := try_heal_structured_output(raw_text, schema)) is not None:
                return {**res, "parsed": healed, "parsing_error": None} if include_raw else healed

            err = res.get("parsing_error")
            resp_meta = getattr(raw_msg, "response_metadata", None)
            meta = (
                {"finish_reason": resp_meta["finish_reason"]}
                if isinstance(resp_meta, dict) and "finish_reason" in resp_meta
                else {}
            )
            raise StructuredOutputError(
                message=f"LLM structured output failed for {schema.__name__}: {err or 'empty parsed'}",
                raw_output=raw_text,
                schema_name=schema.__name__,
                metadata=meta,
            ) from err

        return chain | RunnableLambda(_heal_or_raise)
