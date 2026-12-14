# /app/assembly/param_binding.py
"""装配期参数自适应绑定（装配层入口，实现收敛在 infra 层避免重复）。"""
from infra.param_binding import bind_kwargs

__all__ = ["bind_kwargs"]
