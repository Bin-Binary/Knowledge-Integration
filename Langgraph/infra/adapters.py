# infra/adapters.py（5 行向后兼容门面）
from infra.llm.adapters import HybridLangChainAdapter, LangChainStructuredAdapter

__all__ = ["LangChainStructuredAdapter", "HybridLangChainAdapter"]
