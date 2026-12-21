"""Evolution emitter stage: consumes llm_proposal and delegates to external evolution bridge."""

from __future__ import annotations

from typing import Any, Dict

from ..contracts import RoutePath, TriageEnvelope
from ..registry import TriageStageRegistry


@TriageStageRegistry.register("evolution_emitter", description="未知提案落盘与生命周期2实战校验委托")
class EvolutionEmitterStage:
    stage_id = "evolution_emitter"

    def __init__(self, evolution_bridge: Any = None) -> None:
        self._bridge = evolution_bridge

    def process(self, envelope: TriageEnvelope) -> TriageEnvelope:
        outcome = envelope.classification
        if (
            self._bridge is None
            or outcome is None
            or outcome.route_path is not RoutePath.UNKNOWN_NEEDS_AI
            or "llm_proposal" not in envelope.diagnostics
        ):
            return envelope.with_stage(self.stage_id)

        payload: Dict[str, Any] = {
            "incident_id": envelope.incident_id,
            "source": envelope.source,
            "unknown_fragments": outcome.unknown_fragments,
            "llm_proposal": envelope.diagnostics["llm_proposal"],
            "ledger_digest": envelope.diagnostics.get("ledger_digest", ""),
        }
        proposal_id = self._bridge.emit_debug_proposal(payload)
        task_id = self._bridge.delegate_verification(proposal_id, payload)
        return (
            envelope
            .with_diagnostic("inbox_proposal_id", proposal_id)
            .with_diagnostic("verification_task_id", task_id)
            .with_stage(self.stage_id)
        )