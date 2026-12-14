# /infra/param_binding.py
"""装配期参数自适应绑定（基础设施层通用工具）。

职责单一：把"候选参数集合"按目标可调用对象的真实签名裁剪成"可安全透传的关键字参数"。
这样装配层不必逐个记住每个构件有哪些旋钮：
- 新增预算/治理旋钮：只在配置模型追加字段，装配代码零改动；
- 构件删除或重命名参数：装配层自动跳过，不会因多余关键字而崩溃。
"""
from __future__ import annotations

import inspect
from typing import Any, Callable, Dict, Mapping

_BINDABLE_KINDS = (
    inspect.Parameter.POSITIONAL_OR_KEYWORD,
    inspect.Parameter.KEYWORD_ONLY,
)


def bind_kwargs(target: Callable[..., Any], candidates: Mapping[str, Any]) -> Dict[str, Any]:
    """按 target 的实际签名过滤候选参数。

    规则：
    - target 声明了 **kwargs：全部候选原样透传，由被调方自行取舍；
    - 否则仅保留签名中真实存在的关键字参数，多余候选静默丢弃；
    - 签名无法反射时退化为全量透传，保证不因内省失败而丢参数。
    """
    try:
        signature = inspect.signature(target)
    except (TypeError, ValueError):
        return dict(candidates)

    params = signature.parameters
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return dict(candidates)

    accepted = {name for name, p in params.items() if p.kind in _BINDABLE_KINDS}
    return {key: value for key, value in candidates.items() if key in accepted}


__all__ = ["bind_kwargs"]
