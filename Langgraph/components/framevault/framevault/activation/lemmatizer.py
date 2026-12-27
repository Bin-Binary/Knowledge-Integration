"""英文词形还原：nltk 可用则用之（零网络 I/O，读本地 wordnet），否则确定性规则还原兜底。"""
import importlib
from functools import lru_cache

_MIN_STEM = 3
_RULES = (("ies", "y"), ("'s", ""), ("es", ""), ("s", ""), ("ed", ""), ("ed", "e"),
          ("ing", ""), ("ing", "e"), ("er", ""), ("ly", ""))


class RuleLemmatizer:
    """确定性后缀剥离；不完美，但同一输入恒得同一输出。"""

    def lemmas(self, word: str) -> tuple[str, ...]:
        word = word.lower()
        found = [word] + [
            word[: -len(suffix)] + restore
            for suffix, restore in _RULES
            if word.endswith(suffix) and len(word) - len(suffix) >= _MIN_STEM
        ]
        return tuple(dict.fromkeys(found))


class NltkLemmatizer:
    """动词 / 名词双重还原；本地 wordnet 数据缺失时回退规则还原。"""

    def __init__(self):
        self._lemmatizer = importlib.import_module("nltk.stem").WordNetLemmatizer()

    def lemmas(self, word: str) -> tuple[str, ...]:
        word = word.lower()
        try:
            found = [word] + [self._lemmatizer.lemmatize(word, pos) for pos in ("v", "n")]
        except LookupError:
            return RuleLemmatizer().lemmas(word)
        return tuple(dict.fromkeys(found))


class LowerOnly:
    """不做还原，仅小写归一。"""

    def lemmas(self, word: str) -> tuple[str, ...]:
        return (word.lower(),)


@lru_cache(maxsize=None)  # 导入 nltk 代价高，按模式缓存单例
def resolve_lemmatizer(mode: str = "auto"):
    """auto | rule | nltk | none。显式要求 nltk 而不可用时直接报错，不静默降级。"""
    if mode == "none":
        return LowerOnly()
    if mode == "rule":
        return RuleLemmatizer()
    try:
        return NltkLemmatizer()
    except ImportError:
        if mode == "nltk":
            raise
        return RuleLemmatizer()
