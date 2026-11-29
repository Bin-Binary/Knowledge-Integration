import asyncio
import math
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from protocols.evaluation import QualityEvaluatorProtocol
from infra.observability import (
    EvaluationObservation,
    EvaluationObservabilityDecorator,
    MetricCalculatorProtocol,
    MetricRegistry,
    ObservationSinkProtocol,
    SinkRegistry,
    VisualizableProtocol,
)


@dataclass
class DummyItem:
    info_id: str
    information: str


class StubEvaluator(QualityEvaluatorProtocol[DummyItem]):
    def __init__(self, fixed_score: float = 0.85) -> None:
        self._fixed_score = fixed_score
        self.called_count = 0

    async def evaluate(self, item: DummyItem) -> float:
        self.called_count += 1
        return self._fixed_score


class MemoryCaptureSink(ObservationSinkProtocol):
    def __init__(self) -> None:
        self.observations: List[EvaluationObservation] = []

    def record(self, obs: EvaluationObservation) -> None:
        self.observations.append(obs)

    def render(self, output_path: Optional[str] = None) -> str:
        return output_path or "memory://captured"


class TestObservabilityComponent(unittest.TestCase):
    def test_auto_discovery_registries(self) -> None:
        MetricRegistry.discover()
        SinkRegistry.discover()
        self.assertIn("shannon_entropy", MetricRegistry._registry)
        self.assertIn("html_chart", SinkRegistry._registry)

    def test_shannon_entropy_math_accuracy(self) -> None:
        calc = MetricRegistry.create("shannon_entropy")

        empty_res = calc.compute("")
        self.assertEqual(empty_res["shannon_entropy"], 0.0)
        self.assertEqual(empty_res["total_bits"], 0.0)

        zero_res = calc.compute("哈哈哈哈哈哈")
        self.assertEqual(zero_res["shannon_entropy"], 0.0)
        self.assertEqual(zero_res["char_count"], 6.0)
        self.assertEqual(zero_res["unique_chars"], 1.0)

        uniform_res = calc.compute("依赖倒置原则")
        self.assertAlmostEqual(uniform_res["shannon_entropy"], math.log2(6), places=4)
        self.assertAlmostEqual(uniform_res["total_bits"], math.log2(6) * 6, places=2)

    def test_decorator_protocol_compliance_and_passthrough(self) -> None:
        sink = MemoryCaptureSink()
        inner = StubEvaluator(fixed_score=0.92)
        decorator = EvaluationObservabilityDecorator(
            inner=inner,
            domain="unit_test_domain",
            sink=sink,
        )

        self.assertIsInstance(decorator, QualityEvaluatorProtocol)
        self.assertIsInstance(decorator, VisualizableProtocol)

        item = DummyItem(info_id="doc_101", information="依赖倒置原则")
        score = asyncio.run(decorator.evaluate(item))

        self.assertEqual(score, 0.92)
        self.assertEqual(inner.called_count, 1)
        self.assertEqual(len(sink.observations), 1)
        obs = sink.observations[0]
        self.assertEqual(obs.domain, "unit_test_domain")
        self.assertEqual(obs.item_id, "doc_101")
        self.assertEqual(obs.quality_score, 0.92)
        self.assertAlmostEqual(obs.metrics["shannon_entropy"], math.log2(6), places=4)

    def test_observability_fault_isolation(self) -> None:
        class BrokenMetric(MetricCalculatorProtocol):
            @property
            def name(self) -> str:
                return "broken_metric"

            def compute(self, text: str, raw_item: Any = None) -> Dict[str, float]:
                raise RuntimeError("模拟指标算子崩溃")

        inner = StubEvaluator(fixed_score=0.77)
        decorator = EvaluationObservabilityDecorator(
            inner=inner,
            calculators=[BrokenMetric()],
            sink=MemoryCaptureSink(),
        )

        score = asyncio.run(decorator.evaluate(DummyItem("doc_err", "测试容错")))
        self.assertEqual(score, 0.77)
        self.assertEqual(inner.called_count, 1)

    def test_ocp_custom_metric_extension_and_html_render(self) -> None:
        @MetricRegistry.register("test_char_diversity")
        class CharDiversityMetric(MetricCalculatorProtocol):
            @property
            def name(self) -> str:
                return "test_char_diversity"

            def compute(self, text: str, raw_item: Any = None) -> Dict[str, float]:
                return {"char_diversity": round(len(set(text)) / len(text), 4) if text else 0.0}

        scope = "unittest_shared_scope"
        eval_a = EvaluationObservabilityDecorator(
            inner=StubEvaluator(0.3),
            domain="domain_a",
            enabled_metrics=["shannon_entropy", "test_char_diversity"],
            scope_key=scope,
        )
        eval_b = EvaluationObservabilityDecorator(
            inner=StubEvaluator(0.9),
            domain="domain_b",
            enabled_metrics=["shannon_entropy", "test_char_diversity"],
            scope_key=scope,
        )

        asyncio.run(eval_a.evaluate(DummyItem("a1", "重复重复重复重复")))
        asyncio.run(eval_b.evaluate(DummyItem("b1", "依赖倒置原则与开闭原则")))

        with tempfile.TemporaryDirectory() as tmp_dir:
            output_html = Path(tmp_dir) / "test_report.html"
            generated_path = eval_b.export_visualization(str(output_html))
            self.assertTrue(Path(generated_path).exists())
            html_content = Path(generated_path).read_text(encoding="utf-8")
            self.assertIn("domain_a", html_content)
            self.assertIn("domain_b", html_content)
            self.assertIn("shannon_entropy", html_content)
            self.assertIn("char_diversity", html_content)


if __name__ == "__main__":
    unittest.main(verbosity=2)
