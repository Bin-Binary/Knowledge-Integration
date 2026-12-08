# /infra/llm/adapters.py
# infra/llm/adapters.py（62 行）
from typing import Any, AsyncIterator, Dict, List, Literal, Optional, Sequence, Type, TypeVar

from langchain_core.language_models import BaseChatModel
from pydantic import BaseModel

from infra.observability import log_execution
from protocols import StreamingLLMProtocol, StructuredLLMProtocol
from protocols.llm import ToolCallingLLMProtocol

T = TypeVar("T", bound=BaseModel)


class LangChainStructuredAdapter(StructuredLLMProtocol):
    """极简结构化输出协议适配器（自愈与容灾已统一下沉至 ResilientChatModel）"""

    def __init__(
        self,
        chat_model: BaseChatModel,
        method: Optional[Literal["function_calling", "json_mode", "json_schema"]] = None,
    ) -> None:
        self.chat_model = chat_model
        self.method = method

    def _ensure_json_keyword(self, messages: List[Dict[str, str]]) -> List[Dict[str, str]]:
        if self.method != "json_mode" or any("json" in m.get("content", "").lower() for m in messages):
            return messages
        safe = [dict(m) for m in messages]
        hint = "\n请严格以合法的 JSON 格式输出结果。"
        if safe and safe[0].get("role") == "system":
            safe[0]["content"] += hint
        else:
            safe.insert(0, {"role": "system", "content": hint.strip()})
        return safe

    @log_execution("LLM.generate_structured")
    async def generate_structured(
        self,
        messages: List[Dict[str, str]],
        response_schema: Type[T],
        **kwargs: Any,
    ) -> T:
        build_kwargs: Dict[str, Any] = {"method": self.method} if self.method is not None else {}
        structured_llm = self.chat_model.with_structured_output(response_schema, **build_kwargs)
        return await structured_llm.ainvoke(self._ensure_json_keyword(messages), **kwargs)


class HybridLangChainAdapter(
    LangChainStructuredAdapter,
    StreamingLLMProtocol,
    ToolCallingLLMProtocol,
):
    """同时具备强类型结构化输出、纯文本流式与 Function Calling 工具调用能力的复合适配器"""

    async def astream_text(
        self,
        messages: List[Dict[str, str]],
        **kwargs: Any,
    ) -> AsyncIterator[str]:
        async for chunk in self.chat_model.astream(messages, **kwargs):
            if chunk.content:
                yield str(chunk.content)

    @log_execution("LLM.generate_with_tools")
    async def generate_with_tools(
        self,
        messages: Sequence[Any],
        tools: Sequence[Any],
        **kwargs: Any,
    ) -> Any:
        bound_llm = self.chat_model.bind_tools(list(tools)) if tools else self.chat_model
        return await bound_llm.ainvoke(list(messages), **kwargs)
