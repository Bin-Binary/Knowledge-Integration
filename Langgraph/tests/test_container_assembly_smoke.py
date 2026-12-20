# tests/test_container_assembly_smoke.py
from __future__ import annotations

from pathlib import Path

from app import container
from config.business_config import load_business_config
from config.system_config import AgentSystemConfig

_ROOT = Path(__file__).resolve().parents[1]


def _load_cfgs() -> tuple[AgentSystemConfig, object]:
    sys_cfg = AgentSystemConfig.load_from_json(_ROOT / "config" / "agent_settings.json")
    biz_cfg = load_business_config(
        _ROOT / "config" / "intent_catalog.json",
        _ROOT / "config" / "route_catalog.json",
    )
    return sys_cfg, biz_cfg


def test_dual_graph_assembly_passes_budget_knobs(monkeypatch) -> None:
    """装配 smoke：双图可构建，且预算参数确实透传到中间件装配层"""
    captured: dict[str, int] = {}
    real_builder = container._build_graph_middlewares

    def spy(*args, **kwargs):
        captured.update(kwargs)
        return real_builder(*args, **kwargs)

    monkeypatch.setattr(container, "_build_graph_middlewares", spy)
    sys_cfg, biz_cfg = _load_cfgs()

    stream_off, stream_on, _mcp = container.assemble_dual_graphs(sys_cfg, biz_cfg)

    assert stream_off is not stream_on
    assert captured["memory_recall_top_k"] == sys_cfg.execution_budget.defaults.memory_recall_top_k