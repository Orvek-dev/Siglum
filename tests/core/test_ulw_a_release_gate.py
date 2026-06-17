from __future__ import annotations

import json

from siglum.release_gated_ulw_runtime import build_ulw_a_release_status


def test_ulw_a14_release_gate_requires_all_public_evidence() -> None:
    payload = build_ulw_a_release_status(target_version="1.0.0a14").to_payload()

    assert payload["target_version"] == "1.0.0a14"
    assert payload["decision"] == "blocked"
    assert payload["release_gate_ready"] is False
    assert payload["soak_24h_required"] is False
    assert payload["soak_24h_passed"] is False
    assert payload["live_production_claimed"] is False
    assert payload["required_checkpoint_evidence"] == [
        "red_green_tests_captured",
        "manual_qa_evidence_captured",
        "independent_review_approved",
        "full_suite_green",
        "ruff_clean",
        "editable_install_smoke",
        "git_push_complete",
    ]
    assert "independent_review_required" in payload["blocked_reasons"]


def test_ulw_a14_release_gate_ready_when_evidence_is_complete() -> None:
    payload = build_ulw_a_release_status(
        target_version="1.0.0a14",
        red_green=True,
        manual_qa=True,
        independent_review=True,
        full_suite=True,
        ruff=True,
        editable_install=True,
        git_push=True,
    ).to_payload()

    assert payload["decision"] == "report"
    assert payload["release_gate_ready"] is True
    assert payload["blocked_reasons"] == []
    assert "24h soak" in json.dumps(payload)
