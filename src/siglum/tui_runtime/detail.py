from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Mapping

from pydantic import JsonValue

from siglum.operator_inbox_runtime import approval_effect_for, pending_card
from siglum.security.credentials import redact_secret_spans
from siglum.trust_loop_runtime import SQLiteApprovalQueue, SQLiteControlPlaneStore, TrustLoopAction

from .cards import ApprovalCardView, approval_card_view


def pending_card_views(
    *,
    queue: SQLiteApprovalQueue,
    store: SQLiteControlPlaneStore,
    records: tuple[dict[str, JsonValue], ...],
    now: datetime,
) -> tuple[ApprovalCardView, ...]:
    reasons = _decision_reasons_by_action_id(records)
    precedents = _approved_precedents_by_capability(store)
    views: list[ApprovalCardView] = []
    for parked in queue.pending(now=now):
        card = pending_card(parked)
        card["run_id"] = parked.action.run_id
        card["approval_effect"] = approval_effect_for(parked)
        card["approval_effect_label"] = _plain_approval_effect(str(card["approval_effect"]))
        card["payload_detail"] = _payload_detail(card.get("payload"))
        card["scope"] = _scope_label(parked.action.payload, network_host=parked.action.network_host)
        card["why"] = reasons.get(parked.action.action_id, "operator approval required")
        card["precedent"] = "approved {0}x".format(
            precedents.get(parked.action.capability_id, 0)
        )
        card["undo"] = _undo_label(parked.action.reversibility.value)
        views.append(approval_card_view(card, now=now))
    return tuple(views)


def _decision_reasons_by_action_id(
    records: tuple[dict[str, JsonValue], ...]
) -> dict[str, str]:
    reasons: dict[str, str] = {}
    for record in records:
        if str(record.get("kind", "")) != "decision_receipt":
            continue
        payload = _payload(record)
        action_id = payload.get("action_id")
        reason = payload.get("reason")
        if isinstance(action_id, str) and isinstance(reason, str) and reason.strip():
            reasons[action_id] = reason.strip()
    return reasons


def _approved_precedents_by_capability(store: SQLiteControlPlaneStore) -> dict[str, int]:
    precedents: dict[str, int] = {}
    for row in store.queue_rows(status="approved"):
        action_json = row[2]
        try:
            action = TrustLoopAction.model_validate_json(action_json)
        except ValueError:
            continue
        precedents[action.capability_id] = precedents.get(action.capability_id, 0) + 1
    return precedents


def _plain_approval_effect(effect: str) -> str:
    if "hard-risk" in effect:
        return "allow this exact request once after confirmation"
    if "exact_payload_replay_once" in effect:
        return "allow this exact request once"
    return effect or "unknown"


def _scope_label(payload: Mapping[str, JsonValue], *, network_host: str | None) -> str:
    for key in ("path", "file_path", "url", "recipient", "command", "query"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return redact_secret_spans(value.strip())[:160]
    if network_host is not None:
        return network_host
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)[:160]


def _payload_detail(value: JsonValue | None) -> str:
    if not isinstance(value, dict):
        return "{}"
    normalized = {str(key): _normalize_redaction(item) for key, item in value.items()}
    return json.dumps(normalized, ensure_ascii=False, sort_keys=True)[:220]


def _normalize_redaction(value: JsonValue) -> JsonValue:
    match value:
        case str() as text:
            return re.sub(r"\b[a-zA-Z]{2,}-\.\.\.redacted\b", "[redacted-secret]", text)
        case list() as items:
            return [_normalize_redaction(item) for item in items]
        case dict() as mapping:
            return {str(child_key): _normalize_redaction(item) for child_key, item in mapping.items()}
        case _:
            return value


def _undo_label(reversibility: str) -> str:
    if reversibility == "irreversible":
        return "irreversible"
    return "reversible"


def _payload(record: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
    try:
        parsed = json.loads(str(record.get("payload_json", "{}")))
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}
