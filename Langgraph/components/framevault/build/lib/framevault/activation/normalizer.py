"""五步分级归一化的前三步：标识符拆分 ➔ 别名归一 ➔ 中英双轨词元。读侧激活与写侧候选发现共用。"""
import re

_EN_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9]*")
_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")
_CASE_SPLIT_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_MAX_ALIAS_HOPS = 2


def split_identifier(text: str) -> tuple[str, ...]:
    """AuthMiddleware / frame_index ➔ 英文词；中文连续片段各自成轨。去重保序。"""
    tokens = []
    for word in _EN_TOKEN_RE.findall(text):
        tokens += [part.lower() for part in _CASE_SPLIT_RE.split(word) if part]
    tokens += _CJK_RUN_RE.findall(text)
    return tuple(dict.fromkeys(tokens))


def is_cjk(token: str) -> bool:
    return _CJK_RUN_RE.fullmatch(token) is not None


def cjk_text(text: str) -> str:
    return "".join(_CJK_RUN_RE.findall(text))


def apply_alias(tokens, alias_map) -> dict[str, str]:
    """别名归一（k8s ➔ kubernetes、重构 ➔ refactor）：原词元 ➔ 归一后词元。"""
    resolved = {}
    for token in tokens:
        target = token
        for _ in range(_MAX_ALIAS_HOPS):
            target = alias_map.get(target, target)
        resolved[token] = target
    return resolved


def alias_hits(query: str, alias_map) -> dict[str, str]:
    """中文别名按子串命中：查询中的连续中文片段往往不是裸词元（如“帮我重构这个模块”）。"""
    cjk = cjk_text(query)
    return {key: mapped for key, mapped in alias_map.items() if is_cjk(key) and key in cjk}


def bigrams(text: str) -> frozenset[str]:
    return frozenset(text[i : i + 2] for i in range(len(text) - 1))
