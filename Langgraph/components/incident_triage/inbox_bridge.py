"""Default inbox writer bridge: persists evolution proposals to 10_inbox/debug/."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Union

import yaml

_CONFIG_DIR = Path(__file__).parent / "configs"
_DEFAULT_CORPORA = _CONFIG_DIR / "corpora"


def _sig(pattern: str) -> str:
    normalized = "".join(pattern.split()).lower()
    return hashlib.md5(normalized.encode()).hexdigest()[:6]


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class InboxWriterBridge:
    """Concrete TriageEvolutionBridgeProtocol.

    Writes LLM-proposed fingerprint drafts to ``10_inbox/debug/`` as YAML
    proposal files with paired evidence JSON, following the corpora lifecycle.
    """

    def __init__(self, corpora_dir: Optional[Union[str, Path]] = None) -> None:
        self._corpora = Path(corpora_dir) if corpora_dir else _DEFAULT_CORPORA
        self._inbox = self._corpora / "10_inbox" / "debug"

    def emit_debug_proposal(self, payload: Dict[str, Any]) -> str:
        proposal = payload.get("llm_proposal", {})
        problem_type = proposal.get("problem_type", "unknown")
        patterns = proposal.get("patterns", [])
        primary_pattern = patterns[0] if patterns else ""
        sig = _sig(primary_pattern)
        proposal_id = f"{problem_type}__{sig}"
        ts = _now_iso()
        core_fields = proposal.get("core_fields", {})
        proposal_type = "new_frame" if proposal.get("proposal_type") == "new_problem_type" else "append_lu"

        yaml_content: Dict[str, Any] = {
            "evolution_meta": {
                "proposal_id": proposal_id,
                "stage": "debug",
                "proposal_type": proposal_type,
                "target_relpath": f"issues_categorize/{problem_type}.yaml",
                "confidence": 0.45,
                "sample_size": 1,
                "created_at": ts,
                "updated_at": ts,
                "verification_report": None,
            },
            "problem_types": [
                {
                    "problem_type": problem_type,
                    "category": proposal.get("category", "build"),
                    "description": proposal.get("summary", ""),
                    "patterns": patterns,
                }
            ],
        }
        if core_fields:
            yaml_content["convergence_rules"] = [
                {"problem_type": problem_type, "low_token_patterns": [], "core_fields": core_fields}
            ]

        yaml_dir = self._inbox / "issues_categorize"
        yaml_dir.mkdir(parents=True, exist_ok=True)
        (yaml_dir / f"{proposal_id}.yaml").write_text(
            yaml.dump(yaml_content, allow_unicode=True, default_flow_style=False, sort_keys=False),
            encoding="utf-8",
        )

        evidence: Dict[str, Any] = {
            "proposal_id": proposal_id,
            "pattern_signature": sig,
            "samples": [
                {
                    "job_name": payload.get("source", ""),
                    "captured_at": ts,
                    "windows_text": "\n".join(payload.get("unknown_fragments", [])),
                    "hit_low_tokens": [],
                    "llm_predicted_core": core_fields,
                }
            ],
            "sandbox_verification": {
                "verified_at": None,
                "positive_recall_rate": None,
                "golden_set_regression_drift": None,
                "formal_lint_passed": None,
            },
        }
        evidence_dir = self._inbox / "evidence"
        evidence_dir.mkdir(parents=True, exist_ok=True)
        (evidence_dir / f"{proposal_id}.json").write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return proposal_id

    def delegate_verification(self, proposal_id: str, problem_context: Dict[str, Any]) -> str:
        return f"VERIFY-{proposal_id}-{_now_iso()}"
