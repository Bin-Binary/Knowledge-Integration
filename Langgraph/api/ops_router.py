# api/ops_router.py（完全独立的外挂观测路由，与业务组件零耦合）
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Query
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from infra.observability import (
    EvaluationObservation,
    MetricRegistry,
    SinkRegistry,
)

ops_router = APIRouter(prefix="/v1/ops/observability", tags=["Observability"])


class AdhocInspectRequest(BaseModel):
    """管理员主动投喂文本进行多维指标（含香农熵）即时分析与入库看板"""
    domain: str = Field(default="manual_inspect", description="观测域标签")
    items: List[str] = Field(..., min_length=1, description="待分析的文本列表")
    quality_scores: Optional[List[float]] = Field(default=None, description="可选的外部参考分")
    enabled_metrics: Optional[List[str]] = Field(default=None, description="指定指标算子，默认全部自发现指标")
    scope: str = Field(default="global", description="目标看板作用域")


@ops_router.post("/inspect")
async def inspect_texts(payload: AdhocInspectRequest):
    """无需触发内部业务流水线，管理员直接投喂样本即可计算香农熵并写入看板"""
    calculators = MetricRegistry.create_many(payload.enabled_metrics)
    sink = SinkRegistry.create_scoped("html_chart", scope_key=payload.scope)

    results: List[Dict[str, Any]] = []
    for idx, text in enumerate(payload.items):
        merged_metrics: Dict[str, float] = {}
        for calc in calculators:
            merged_metrics.update(calc.compute(text))

        score = (
            payload.quality_scores[idx]
            if payload.quality_scores and idx < len(payload.quality_scores)
            else 0.0
        )
        obs = EvaluationObservation(
            timestamp=time.time(),
            domain=payload.domain,
            item_id=f"adhoc_{idx + 1}",
            quality_score=round(score, 4),
            metrics=merged_metrics,
        )
        sink.record(obs)
        results.append({"item_id": obs.item_id, "metrics": merged_metrics})

    return JSONResponse(content={"scope": payload.scope, "analyzed": len(results), "results": results})


@ops_router.get("/report", response_class=HTMLResponse)
async def get_observability_report(scope: str = Query("global")):
    """浏览器直出交互式香农熵演化看板"""
    sink = SinkRegistry.get_shared(scope)
    if sink is None:
        return HTMLResponse(
            content=(
                "<html><body style='background:#0f172a;color:#94a3b8;font-family:sans-serif;padding:3rem;text-align:center;'>"
                f"<h2>观测作用域 [{scope}] 暂无数据</h2>"
                "<p>可通过 POST /v1/ops/observability/inspect 投喂样本或挂载旁路采集后刷新查看。</p>"
                "</body></html>"
            )
        )

    with tempfile.NamedTemporaryFile(suffix=".html", delete=False) as tmp:
        tmp_path = tmp.name
    try:
        rendered_path = sink.render(output_path=tmp_path)
        return HTMLResponse(content=Path(rendered_path).read_text(encoding="utf-8"))
    finally:
        Path(tmp_path).unlink(missing_ok=True)
