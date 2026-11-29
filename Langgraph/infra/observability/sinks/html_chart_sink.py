import json
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from infra.observability.core import (
    EvaluationObservation,
    ObservationSinkProtocol,
    SinkRegistry,
)


@SinkRegistry.register("html_chart")
class HtmlChartObservationSink(ObservationSinkProtocol):
    """内置自发现可视化后端：自动发现动态扩展的指标字段并生成多曲线交互看板"""

    _PALETTE = [
        "#38bdf8",
        "#f472b6",
        "#fbbf24",
        "#a78bfa",
        "#34d399",
        "#fb923c",
    ]

    def __init__(
        self,
        default_output: str = "observability_report.html",
        exclude_keys: Optional[List[str]] = None,
    ) -> None:
        self._records: List[EvaluationObservation] = []
        self._default_output = default_output
        self._exclude_keys = set(
            exclude_keys or ["total_bits", "char_count", "unique_chars"]
        )

    def record(self, obs: EvaluationObservation) -> None:
        self._records.append(obs)

    def render(self, output_path: Optional[str] = None) -> str:
        target = Path(output_path or self._default_output)
        labels = [
            f"#{i+1} [{r.domain}] {datetime.fromtimestamp(r.timestamp).strftime('%H:%M:%S')} ({r.item_id[:8]})"
            for i, r in enumerate(self._records)
        ]
        scores = [r.quality_score for r in self._records]

        metric_keys: List[str] = []
        seen = set()
        for r in self._records:
            for k in r.metrics.keys():
                if k not in seen and k not in self._exclude_keys:
                    seen.add(k)
                    metric_keys.append(k)

        datasets: List[Dict[str, object]] = [
            {
                "label": "quality_score [0~1]",
                "data": scores,
                "borderColor": "#4ade80",
                "borderDash": [5, 5],
                "yAxisID": "yScore",
                "tension": 0.25,
            }
        ]

        for idx, key in enumerate(metric_keys):
            color = self._PALETTE[idx % len(self._PALETTE)]
            datasets.append(
                {
                    "label": key,
                    "data": [r.metrics.get(key) for r in self._records],
                    "borderColor": color,
                    "yAxisID": "yMetric",
                    "tension": 0.25,
                }
            )

        html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <title>通用信息质量评估可观测性看板</title>
  <script src="https://jsdelivr.net"></script>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; margin: 2rem; background: #0f172a; color: #f8fafc; }}
    .card {{ background: #1e293b; padding: 1.5rem; border-radius: 12px; max-width: 1150px; margin: auto; }}
  </style>
</head>
<body>
  <div class="card">
    <h2>多维信息指标演化轨迹与质量评分对比（共 {len(self._records)} 条样本）</h2>
    <canvas id="obsChart" height="120"></canvas>
  </div>
  <script>
    new Chart(document.getElementById('obsChart'), {{
      type: 'line',
      data: {{
        labels: {json.dumps(labels, ensure_ascii=False)},
        datasets: {json.dumps(datasets, ensure_ascii=False)}
      }},
      options: {{
        interaction: {{ mode: 'index', intersect: false }},
        scales: {{
          yMetric: {{ type: 'linear', position: 'left', title: {{ display: true, text: '观测指标值' }} }},
          yScore: {{ type: 'linear', position: 'right', min: 0, max: 1, grid: {{ drawOnChartArea: false }}, title: {{ display: true, text: '质量评分' }} }}
        }}
      }}
    }});
  </script>
</body>
</html>"""
        target.write_text(html, encoding="utf-8")
        return str(target.resolve())
