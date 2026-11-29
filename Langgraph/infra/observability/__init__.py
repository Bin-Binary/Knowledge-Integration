from infra.observability import legacy_context as _legacy
from infra.observability.legacy_context import *
from infra.observability.core import (
    EvaluationObservation,
    EvaluationObservabilityDecorator,
    MetricCalculatorProtocol,
    MetricRegistry,
    ObservationSinkProtocol,
    SinkRegistry,
    VisualizableProtocol,
)

_legacy_all = getattr(_legacy, "__all__", [k for k in dir(_legacy) if not k.startswith("_")])
__all__ = list(dict.fromkeys([
    *_legacy_all,
    "EvaluationObservation",
    "EvaluationObservabilityDecorator",
    "MetricCalculatorProtocol",
    "MetricRegistry",
    "ObservationSinkProtocol",
    "SinkRegistry",
    "VisualizableProtocol",
]))
