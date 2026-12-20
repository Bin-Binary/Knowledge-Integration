# tests/test_token_usage_capture.py
"""第 3 批（F19/F20）定向单测：usage 三元组解析、会话级累计、经济学五指标与流式分块。"""
from __future__ import annotations

import asyncio
from typing import Any, List, Optional

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult

from components.planning.plan_solve_agent import _split_text
from infra.llm.resilient_model import ResilientChatModel
from infra.observability.token_usage import TokenUsageRecorder, extract_usage


def _chat_result(usage: dict) -> ChatResult:
    return ChatResult(
        generations=[ChatGeneration(message=AIMessage(content="ok"))],
        llm_output={"token_usage": usage},
    )


class _FakeChatModel(BaseChatModel):
    """最小假模型：固定回放 usage，验证 ResilientChatModel 自包含采集链路"""

    @property
    def _llm_type(self) -> str:
        return "fake_usage"

    def _generate(
        self, messages: List[BaseMessage], stop: Optional[List[str]] = None,
        run_manager: Any = None, **kwargs: Any,
    ) -> ChatResult:
        return _chat_result(
            {"prompt_tokens": 120, "completion_tokens": 30,
             "prompt_tokens_details": {"cached_tokens": 40}}
        )


def test_extract_usage_from_chat_result_llm_output() -> None:
    """OpenAI 原生 ChatResult 走 llm_output.token_usage，缓存命中取 prompt_tokens_details"""
    assert extract_usage(_chat_result(
        {"prompt_tokens": 120, "completion_tokens": 30,
         "prompt_tokens_details": {"cached_tokens": 40}}
    )) == (120, 40, 30)


def test_extract_usage_from_ai_message_usage_metadata() -> None:
    """AIMessage.usage_metadata 走 input_tokens / output_tokens / cache_read 形态"""
    message = AIMessage(content="ok", usage_metadata={
        "input_tokens": 100, "output_tokens": 20,
        "total_tokens": 120, "input_token_details": {"cache_read": 60},
    })
    assert extract_usage(message) == (100, 60, 20)


def test_extract_usage_ignores_unknown_payload() -> None:
    """缺失 usage 的载荷必须零值返回，绝不外抛异常"""
    assert extract_usage(None) == (0, 0, 0)
    assert extract_usage(AIMessage(content="no usage")) == (0, 0, 0)


def test_record_accumulates_per_session() -> None:
    """同一 session 多次调用累加，不同 session 相互隔离"""
    recorder = TokenUsageRecorder()
    payload = _chat_result({"prompt_tokens": 10, "cached_tokens": 4, "completion_tokens": 3})
    recorder.record(payload, session_id="s1")
    recorder.record(payload, session_id="s1")
    recorder.record(payload, session_id="s2")
    assert recorder.snapshot("s1") == {
        "prompt_tokens": 20, "cached_tokens": 8, "completion_tokens": 6, "calls": 2,
    }
    assert recorder.snapshot("s2")["calls"] == 1
    recorder.reset("s1")
    assert recorder.snapshot("s1")["calls"] == 0


def test_economics_derives_cache_and_signal() -> None:
    """前缀缓存命中率 = cached/prompt，信噪比 = 未命中输入/输出"""
    recorder = TokenUsageRecorder()
    recorder.record(_chat_result(
        {"prompt_tokens": 200, "cached_tokens": 150, "completion_tokens": 50}
    ), session_id="e1")
    metrics = recorder.economics("e1")
    assert metrics["cache_hit_rate"] == 0.75
    assert metrics["signal_noise_ratio"] == 1.0
    assert metrics["effective_yield_rate"] is None
    assert recorder.economics("empty")["cache_hit_rate"] == 0.0


def test_resilient_model_self_reports_usage() -> None:
    """注入 usage_sink 后，底座在返回结果处自包含采集，上层调用方零改动"""
    recorder = TokenUsageRecorder()
    model = ResilientChatModel(primary=_FakeChatModel(), backup=None, usage_sink=recorder)
    model.invoke([HumanMessage(content="hi")])
    assert recorder.snapshot()["prompt_tokens"] == 120
    assert recorder.snapshot()["cached_tokens"] == 40
    assert recorder.snapshot()["completion_tokens"] == 30


def test_split_text_keeps_boundaries_and_rejoins_losslessly() -> None:
    """长答复按句子边界分块，块长不超上限且拼回原文无损"""
    text = "第一句完整内容。" * 120
    chunks = _split_text(text)
    assert len(chunks) > 1
    assert all(len(chunk) <= 512 for chunk in chunks)
    assert "".join(chunks) == text


def test_split_text_passes_through_short_answer() -> None:
    """短答复不切块，保持原有单 Token 语义"""
    assert _split_text("简短答复。") == ["简短答复。"]
    assert _split_text("") == []

class _StreamingFakeChatModel(_FakeChatModel):
    """流式假模型：仅在收尾 chunk 携带 usage_metadata，验证增量采集不重复计数"""

    async def _astream(
        self, messages: List[BaseMessage], stop: Optional[List[str]] = None,
        run_manager: Any = None, **kwargs: Any,
    ):
        yield ChatGenerationChunk(message=AIMessageChunk(content="ok"))
        yield ChatGenerationChunk(message=AIMessageChunk(
            content="",
            usage_metadata={"input_tokens": 50, "output_tokens": 5, "total_tokens": 55},
        ))


async def _drain_stream(model: BaseChatModel) -> None:
    async for _ in model.astream([HumanMessage(content="hi")]):
        pass


def test_astream_captures_usage_from_final_chunk() -> None:
    """流式路径由收尾 chunk 的 usage_metadata 补齐三元组，空 usage 的中间块零计数"""
    recorder = TokenUsageRecorder()
    model = ResilientChatModel(primary=_StreamingFakeChatModel(), backup=None, usage_sink=recorder)
    asyncio.run(_drain_stream(model))
    assert recorder.snapshot()["prompt_tokens"] == 50
    assert recorder.snapshot()["completion_tokens"] == 5
    assert recorder.snapshot()["calls"] == 1