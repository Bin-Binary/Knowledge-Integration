"""引擎配置：可调配额统一收口于此，全部带零配置安全默认值。"""
import json
from dataclasses import dataclass, field, fields, replace
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping, cast


def _coerce(spec, value):
    """按字段声明还原嵌套配置、tuple 与只读映射。"""
    if isinstance(spec.type, type) and issubclass(spec.type, _Strict):
        return spec.type.from_mapping(value)
    if getattr(spec.type, "__origin__", None) is tuple:
        return tuple(value)
    if isinstance(value, Mapping):
        return MappingProxyType(dict(value))
    return value


class _Strict:
    """共享基类：from_mapping 严格拒绝未知字段，嵌套节递归还原。"""

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "_Strict":
        unknown = set(data) - {f.name for f in fields(cls)}
        if unknown:
            raise ValueError(f"{cls.__name__} 含未知配置项: {sorted(unknown)}")
        kwargs = {
            spec.name: _coerce(spec, data[spec.name])
            for spec in fields(cls)
            if spec.name in data
        }
        return cls(**kwargs)

    def merge(self, overrides: Mapping[str, Any] | None) -> "_Strict":
        return self if not overrides else type(self).from_mapping(
            {**self.to_mapping(), **overrides}
        )

    def to_mapping(self) -> dict:
        out = {}
        for spec in fields(self):
            value = getattr(self, spec.name)
            if isinstance(value, _Strict):
                value = value.to_mapping()
            elif isinstance(value, tuple):
                value = list(value)
            elif isinstance(value, Mapping):
                value = dict(cast(Mapping, value))
            out[spec.name] = value
        return out


@dataclass(frozen=True)
class ScoreConfig(_Strict):
    """读侧确定性计分与四步收敛常量。"""

    exact_match: float = 1.0
    lemma_match: float = 0.9
    bigram_max: float = 0.6
    bilingual_bonus: float = 0.3
    min_score: float = 0.55
    margin_ratio: float = 0.65
    parent_absorb_share: float = 0.5
    max_entry_frames: int = 3
    vector_min_similarity: float = 0.72


@dataclass(frozen=True)
class WriterConfig(_Strict):
    """写侧配额。"""

    min_golden_for_mutation: int = 20
    split_overload_threshold: int = 15
    mutation_backfill: str = "ini"  # ini | strict
    max_annotation_batch: int = 256


@dataclass(frozen=True)
class EngineConfig(_Strict):
    score: ScoreConfig = ScoreConfig()
    writer: WriterConfig = WriterConfig()
    max_annotations_per_lu: int = 20
    max_hops: int = 2
    max_chars_per_info: int = 4000
    lemmatizer: str = "auto"  # auto | rule | nltk | none
    alias_map: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))

    @classmethod
    def load(cls, source: str | Path | Mapping[str, Any] | None) -> "EngineConfig":
        if source is None:
            return cls()
        if isinstance(source, Mapping):
            return cls.from_mapping(source)
        return cls.from_mapping(json.loads(Path(source).read_text(encoding="utf-8")))


def with_config(config: EngineConfig | None) -> EngineConfig:
    """签名自发现的零配置兜底：None 即默认配置。"""
    return config or EngineConfig()


def patched(config: EngineConfig, **overrides) -> EngineConfig:
    """生成测试或局部场景用的派生配置，不改动传入的不可变对象。"""
    section = {}
    for name, value in overrides.items():
        if hasattr(config.score, name):
            section.setdefault("score", {})[name] = value
        elif hasattr(config.writer, name):
            section.setdefault("writer", {})[name] = value
        else:
            section[name] = value
    for key in ("score", "writer"):
        if key in section:
            target = getattr(config, key)
            section[key] = type(target).from_mapping({**target.to_mapping(), **section[key]})
    return replace(config, **section)
