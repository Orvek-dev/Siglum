from __future__ import annotations

from pydantic import JsonValue


def recommended_next_commands(*, include_smoke: bool) -> tuple[str, ...]:
    commands = [
        "siglum live-profile --json",
        "siglum approval-receipt --json",
        "siglum live-preflight --json",
        "siglum live-handoff --json",
        "siglum live-execute-plan --json",
        "siglum live-readiness",
        "siglum live-optin-smoke --scenario happy",
        "siglum live-research-status --json",
        "siglum live-research-workflow --json",
        "siglum live-research-workflow-bundle-status --json",
        "siglum live-research-workflow-bundle-review --json",
        "siglum live-research-workflow-runbook --json",
        "siglum live-research-workflow-preflight-plan --json",
        "siglum live-research-workflow-authorization --json",
        "siglum live-research-workflow-executor-release --json",
        "siglum live-research-workflow-execution-handoff --json",
        "siglum live-research-workflow-loopback-executor --json",
        "siglum live-research-workflow-execution-status --json",
        "siglum live-research-workflow-execution-records --json",
        "siglum live-research-workflow-external-preflight --json",
        "siglum live-research-workflow-external-execution --json",
        "siglum live-research-workflow-ontology-ingestion --json",
        "siglum live-research-workflow-ontology-record --json",
        "siglum doctor",
        "siglum setup --provider",
    ]
    if not include_smoke:
        commands.insert(0, "siglum live --include-smoke --scenario happy")
    return tuple(commands)


def activation_pipeline() -> tuple[dict[str, JsonValue], ...]:
    return (
        _pipeline_stage(
            stage_id="live_profile",
            command="siglum live-profile --json",
            purpose="compose live surface request and lease templates",
        ),
        _pipeline_stage(
            stage_id="approval_receipt",
            command="siglum approval-receipt --json",
            purpose="record local opt-in proof for a known approval gate",
        ),
        _pipeline_stage(
            stage_id="live_preflight",
            command="siglum live-preflight --json",
            purpose="validate receipt, lease, probe, source pin, cleanup, and beta activation",
        ),
        _pipeline_stage(
            stage_id="live_handoff",
            command="siglum live-handoff --json",
            purpose="create operator-reviewable handoff manifest",
        ),
        _pipeline_stage(
            stage_id="live_execute_plan",
            command="siglum live-execute-plan --json",
            purpose="produce dry-run execution plan and cleanup obligations",
        ),
    )


def _pipeline_stage(*, stage_id: str, command: str, purpose: str) -> dict[str, JsonValue]:
    return {
        "stage_id": stage_id,
        "command": command,
        "purpose": purpose,
        "operator_review_required": True,
        "execution_allowed": False,
        "network_opened": False,
        "handler_executed": False,
        "external_delivery_opened": False,
        "live_production_claimed": False,
    }
