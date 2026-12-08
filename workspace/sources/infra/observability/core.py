import importlib
import inspect
import logging
import pkgutil
import time
from dataclasses import dataclass, field
from typing import (
    Any,
    Callable,
    Dict,
    Generic,
    List,
    Optional,
    Protocol,
    Set,
    Type,
    TypeVar,
    runtime_checkable,
)

from protocols.evaluation import QualityEvaluatorProtocol

logger = logging.getLogger(__name__)
ItemT = TypeVar("ItemT")


@dataclass(frozen=True)
class EvaluationObservation:
    """通用单次评估观测快照（领域无关，支持任意多维指标动态挂载）"""

    timestamp: float
    domain: str
    item_id: str
    quality_score: float
    metrics: Dict[str, float] = field(default_factory=dict)


@runtime_checkable
class VisualizableProtocol(Protocol):
    """独立的可视化导出协议（遵守 ISP，不污染 QualityEvaluatorProtocol）"""

    def export_visualization(self, output_path: Optional[str] = None) -> str:
        ...


class MetricCalculatorProtocol(Protocol):
    """观测指标算子协议（DIP 抽象：解耦指标算法与采集调度）"""

    @property
    def name(self) -> str:
        ...

    def compute(self, text: str, raw_item: Any = None) -> Dict[str, float]:
        ...


class ObservationSinkProtocol(Protocol):
    """观测数据接收器协议（DIP 抽象：解耦指标采集与存储/可视化渲染）"""

    def record(self, obs: EvaluationObservation) -> None:
        ...

    def render(self, output_path: Optional[str] = None) -> str:
        ...


class _BasePluginRegistry(Generic[ItemT]):
    """通用自发现插件注册基类（支持自动包扫描 + 构造函数签名按需注入）"""

    _registry: Dict[str, Type[ItemT]]
    _discovered: Set[str]
    _default_package: str

    @classmethod
    def register(cls, name: str) -> Callable[[Type[ItemT]], Type[ItemT]]:
        def _decorator(plugin_cls: Type[ItemT]) -> Type[ItemT]:
            cls._registry[name] = plugin_cls
            return plugin_cls

        return _decorator

    @classmethod
    def discover(cls, package_name: Optional[str] = None) -> None:
        target_pkg = package_name or cls._default_package
        if target_pkg in cls._discovered:
            return
        pkg = importlib.import_module(target_pkg)
        if getattr(pkg, "__path__", None):
            for mod in pkgutil.iter_modules(pkg.__path__):
                if not mod.name.startswith("_"):
                    importlib.import_module(f"{target_pkg}.{mod.name}")
        cls._discovered.add(target_pkg)

    @classmethod
    def create(cls, name: str, **kwargs: Any) -> ItemT:
        cls.discover()
        if name not in cls._registry:
            raise LookupError(
                f"[{cls.__name__}] 未找到插件 '{name}'，可用: {list(cls._registry.keys())}"
            )
        plugin_cls = cls._registry[name]
        sig = inspect.signature(plugin_cls.__init__)
        valid_kwargs = {k: v for k, v in kwargs.items() if k in sig.parameters}
        return plugin_cls(**valid_kwargs)


class MetricRegistry(_BasePluginRegistry[MetricCalculatorProtocol]):
    """观测指标算子注册中心"""

    _registry: Dict[str, Type[MetricCalculatorProtocol]] = {}
    _discovered: Set[str] = set()
    _default_package: str = "infra.observability.metrics"

    @classmethod
    def create_many(
        cls,
        names: Optional[List[str]] = None,
        kwargs_map: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> List[MetricCalculatorProtocol]:
        cls.discover()
        target_names = names if names is not None else list(cls._registry.keys())
        kw = kwargs_map or {}
        return [cls.create(n, **kw.get(n, {})) for n in target_names]


class SinkRegistry(_BasePluginRegistry[ObservationSinkProtocol]):
    """观测后端注册中心"""

    _registry: Dict[str, Type[ObservationSinkProtocol]] = {}
    _shared_instances: Dict[str, ObservationSinkProtocol] = {}
    _discovered: Set[str] = set()
    _default_package: str = "infra.observability.sinks"

    @classmethod
    def create_scoped(
        cls,
        name: str = "html_chart",
        *,
        scope_key: Optional[str] = None,
        **kwargs: Any,
    ) -> ObservationSinkProtocol:
        cls.discover()
        if scope_key and scope_key in cls._shared_instances:
            return cls._shared_instances[scope_key]
        instance = cls.create(name, **kwargs)
        if scope_key:
            cls._shared_instances[scope_key] = instance
        return instance

    @classmethod
    def get_shared(cls, scope_key: str) -> Optional[ObservationSinkProtocol]:
        return cls._shared_instances.get(scope_key)


def _default_extract_text(item: Any) -> str:
    if isinstance(item, str):
        return item
    for attr in ("information", "content", "text", "page_content"):
        val = getattr(item, attr, None)
        if isinstance(val, str):
            return val
    return str(item)


def _default_extract_id(item: Any) -> str:
    for attr in ("info_id", "message_id", "doc_id", "id"):
        val = getattr(item, attr, None)
        if val is not None:
            return str(val)
    return f"anon_{id(item)}"


class EvaluationObservabilityDecorator(
    QualityEvaluatorProtocol[ItemT], VisualizableProtocol, Generic[ItemT]
):
    """通用评估可观测性透明装饰器（组合 N 个指标算子 + 1 个观测后端）"""

    def __init__(
        self,
        inner: QualityEvaluatorProtocol[ItemT],
        *,
        domain: str = "default",
        enabled_metrics: Optional[List[str]] = None,
        metric_kwargs: Optional[Dict[str, Dict[str, Any]]] = None,
        calculators: Optional[List[MetricCalculatorProtocol]] = None,
        sink: Optional[ObservationSinkProtocol] = None,
        sink_name: str = "html_chart",
        scope_key: Optional[str] = None,
        sink_kwargs: Optional[Dict[str, Any]] = None,
        text_extractor: Callable[[ItemT], str] = _default_extract_text,
        id_extractor: Callable[[ItemT], str] = _default_extract_id,
    ) -> None:
        self._inner = inner
        self._domain = domain
        self._calculators = (
            calculators
            if calculators is not None
            else MetricRegistry.create_many(enabled_metrics, metric_kwargs)
        )
        self._sink = sink or SinkRegistry.create_scoped(
            sink_name, scope_key=scope_key, **(sink_kwargs or {})
        )
        self._extract_text = text_extractor
        self._extract_id = id_extractor

    async def evaluate(self, item: ItemT) -> float:
        score = await self._inner.evaluate(item)
        try:
            text = self._extract_text(item)
            merged_metrics: Dict[str, float] = {}
            for calc in self._calculators:
                merged_metrics.update(calc.compute(text, raw_item=item))

            obs = EvaluationObservation(
                timestamp=time.time(),
                domain=self._domain,
                item_id=self._extract_id(item),
                quality_score=round(score, 4),
                metrics=merged_metrics,
            )
            self._sink.record(obs)
        except Exception as exc:
            logger.warning("[Observability] 指标采集失败（已静默隔离）: %s", exc)
        return score

    def export_visualization(self, output_path: Optional[str] = None) -> str:
        return self._sink.render(output_path=output_path)
