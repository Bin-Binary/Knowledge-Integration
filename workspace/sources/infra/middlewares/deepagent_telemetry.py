# infra/middlewares/deepagent_telemetry.py
"""向后兼容门面：实际实现已迁移至 infra.deepagent.middlewares.telemetry"""
from infra.deepagent.middlewares.telemetry import DeepAgentTelemetryMiddleware

__all__ = ["DeepAgentTelemetryMiddleware"]
