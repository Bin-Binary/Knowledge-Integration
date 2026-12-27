"""不可变模型的 JSON 编解码。落盘形态只在这里出现一次，避免各模型各写一套。

注意：模型模块不要使用 `from __future__ import annotations`，否则字段类型在运行期不可见。
"""
from dataclasses import fields, is_dataclass
from enum import Enum
from typing import Any, get_args, get_origin


def to_jsonable(value: Any) -> Any:
    """Enum -> value，tuple -> list，dataclass -> dict，其余原样。"""
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, tuple):
        return [to_jsonable(item) for item in value]
    if is_dataclass(value) and not isinstance(value, type):
        return {f.name: to_jsonable(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, list):
        return [to_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {key: to_jsonable(item) for key, item in value.items()}
    return value


def from_jsonable(cls, data: dict) -> Any:
    """按 dataclass 字段逐一反序列化；未知字段视为结构漂移，直接拒绝。"""
    allowed = {f.name for f in fields(cls)}
    unknown = set(data) - allowed
    if unknown:
        raise ValueError(f"{cls.__name__} 含未知字段: {sorted(unknown)}")
    kwargs = {
        spec.name: _convert(spec.type, data[spec.name])
        for spec in fields(cls)
        if spec.name in data
    }
    return cls(**kwargs)


def _convert(type_hint, value: Any) -> Any:
    if value is None:
        return None
    origin, args = get_origin(type_hint), get_args(type_hint)
    if origin is tuple:  # 定长 tuple[int, int] 与变长 tuple[X, ...] 一律还原为 tuple
        if args and args[-1] is Ellipsis:  # 变长 tuple[X, ...]
            return tuple(_convert(args[0], item) for item in value)
        return tuple(_convert(arg, item) for arg, item in zip(args, value))  # 定长 tuple[int, int]
    if origin is not None and args:  # 联合类型（X | None）：按成员逐个尝试
        return _convert_union(args, value)
    return _convert_one(type_hint, value)


def _convert_union(args, value: Any) -> Any:
    members = [arg for arg in args if arg is not type(None)]
    members.sort(key=lambda arg: isinstance(arg, type), reverse=True)  # 具体类型优先于裸类型别名
    for arg in members:
        converted = _convert(arg, value)
        if converted is not value:
            return converted
    return value


def _convert_one(type_hint, value: Any) -> Any:
    if not isinstance(type_hint, type):
        return value
    if issubclass(type_hint, Enum):
        return type_hint(value) if value in [item.value for item in type_hint] else value
    if is_dataclass(type_hint) and isinstance(value, dict):
        return from_jsonable(type_hint, value)
    return value
