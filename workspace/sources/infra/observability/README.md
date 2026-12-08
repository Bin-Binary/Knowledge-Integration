# 通用质量评估可观测性组件（`infra.observability`）

一个**单一闭合、领域无关、支持指标与后端双向扩展**的基础设施观测组件。香农熵（`shannon_entropy`）作为默认内置指标算子注册其中，任何业务模块均可按需零侵入接入。

## 1. 架构设计原则
* **依赖倒置原则（DIP）**：核心装饰器 `EvaluationObservabilityDecorator` 仅依赖 `QualityEvaluatorProtocol`、`MetricCalculatorProtocol` 与 `ObservationSinkProtocol` 三个抽象契约，与具体业务 Schema 彻底解耦。
* **接口隔离原则（ISP）**：保持 `QualityEvaluatorProtocol` 绝对纯净；可视化导出能力独立抽象为 `VisualizableProtocol`。
* **双向开闭原则（OCP）与自发现**：
  1. **指标维度（`metrics/`）**：`MetricRegistry` 自动扫描 `infra/observability/metrics/`。新增指标只需新建文件并加 `@MetricRegistry.register("name")`。
  2. **后端维度（`sinks/`）**：`SinkRegistry` 自动扫描 `infra/observability/sinks/`。新增落盘/渲染端只需新建文件并加 `@SinkRegistry.register("name")`。

## 2. 目录结构
```text
infra/observability/
├── __init__.py               # 统一导出公共 API
├── core.py                   # 抽象协议、双注册中心、自发现扫描器与通用装饰器
├── README.md                 # 架构说明与扩展指南
├── metrics/                  # 【扩展点 1】观测指标插件目录（自动发现）
│   ├── __init__.py
│   └── shannon_entropy.py    # 内置指标：零阶字符级香农熵 + 总信息量
└── sinks/                    # 【扩展点 2】观测后端插件目录（自动发现）
    ├── __init__.py
    └── html_chart_sink.py    # 内置后端：多指标动态图表看板生成器
```

## 3. 快速接入示例

### 单点包裹与可视化导出
```python
from infra.observability import EvaluationObservabilityDecorator, VisualizableProtocol

observed_evaluator = EvaluationObservabilityDecorator(
    inner=raw_evaluator,
    domain="internal_knowledge",
)

score = await observed_evaluator.evaluate(item)

if isinstance(observed_evaluator, VisualizableProtocol):
    report_path = observed_evaluator.export_visualization("observability_report.html")
```

### 跨模块共享汇总看板（`scope_key`）
```python
from infra.observability import EvaluationObservabilityDecorator, SinkRegistry

eval_a = EvaluationObservabilityDecorator(inner_a, domain="3.1_evaluate", scope_key="global")
eval_b = EvaluationObservabilityDecorator(inner_b, domain="rag_rerank", scope_key="global")

shared_sink = SinkRegistry.get_shared("global")
if shared_sink:
    shared_sink.render("all_domains_report.html")
```

## 4. 扩展新观测指标（OCP 示例）
在 `infra/observability/metrics/` 下新建任意模块（如 `compression_ratio.py`），无需修改任何现有代码：
```python
import zlib
from typing import Any, Dict
from infra.observability import MetricCalculatorProtocol, MetricRegistry

@MetricRegistry.register("compression_ratio")
class CompressionRatioMetric(MetricCalculatorProtocol):
    @property
    def name(self) -> str:
        return "compression_ratio"

    def compute(self, text: str, raw_item: Any = None) -> Dict[str, float]:
        raw = text.encode("utf-8")
        if not raw:
            return {"compression_ratio": 0.0}
        return {"compression_ratio": round(len(zlib.compress(raw)) / len(raw), 4)}
```
