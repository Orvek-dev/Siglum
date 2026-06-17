from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Final, Mapping

from pydantic import JsonValue

from siglum.security.credentials import redact_secret_spans
from siglum.trust_loop_runtime import ParkedAction

APPROVAL_CARD_SCHEMA: Final = "siglum.approval_card.v1"
APPROVAL_CARD_SCHEMA_VERSION: Final = 1
_PRIMARY_PAYLOAD_KEYS: Final = ("command", "path", "url", "recipient", "file_path", "query")
_SENSITIVE_KEYS: Final = frozenset(
    {
        "api_key",
        "apikey",
        "authorization",
        "body",
        "env",
        "environment",
        "headers",
        "password",
        "private_key",
        "secret",
        "token",
    }
)


@dataclass(frozen=True, slots=True)
class ApprovalActionSet:
    enabled: tuple[str, ...]
    disabled: tuple[str, ...]
    confirm_required: bool


def approval_effect_for(parked: ParkedAction) -> str:
    action = parked.action
    hard_risk = action.risk.value == "high" or action.reversibility.value == "irreversible"
    if hard_risk:
        return "exact_payload_replay_once; hard-risk confirm required"
    if "path" in action.payload:
        return "exact_payload_replay_once; optional narrower path grant"
    return "exact_payload_replay_once; optional session remember"


def short_parked_id(parked_action_id: str) -> str:
    parts = [part for part in parked_action_id.split(".") if part]
    return ".".join(parts[-2:]) if len(parts) >= 2 else parked_action_id[-12:]


def pending_card(parked: ParkedAction) -> dict[str, JsonValue]:
    action = parked.action
    effect = approval_effect_for(parked)
    actions = approval_actions(
        risk=action.risk.value,
        reversibility=action.reversibility.value,
        payload=action.payload,
    )
    safe_payload = redacted_payload(action.payload)
    return {
        "schema": APPROVAL_CARD_SCHEMA,
        "schema_version": APPROVAL_CARD_SCHEMA_VERSION,
        "short_id": short_parked_id(parked.parked_action_id),
        "parked_action_id": parked.parked_action_id,
        "capability_id": action.capability_id,
        "host": parked.host,
        "session_id": parked.session_id,
        "risk": action.risk.value,
        "reversibility": action.reversibility.value,
        "payload": safe_payload,
        "payload_summary": safe_payload_summary(safe_payload),
        "approval_effect": effect,
        "legal_actions": list(actions.enabled),
        "disabled_actions": list(actions.disabled),
        "confirm_required": actions.confirm_required,
        "card": {
            "title": "Approval required",
            "what": action.capability_id,
            "why": "operator approval required before release",
            "approval_effect": effect,
            "actions": list(actions.enabled),
        },
        "created_at": parked.created_at.isoformat(),
        "expires_at": parked.expires_at.isoformat(),
        "operator_note": (
            "resolve in Siglum control tower or a separate operator terminal; "
            "do not paste Siglum commands into the governed host"
        ),
    }


def approval_actions(
    *, risk: str, reversibility: str, payload: Mapping[str, JsonValue]
) -> ApprovalActionSet:
    hard_risk = risk == "high" or reversibility == "irreversible"
    if hard_risk:
        return ApprovalActionSet(
            enabled=("allow-once(confirm)", "deny", "why", "freeze"),
            disabled=("remember", "narrow"),
            confirm_required=True,
        )
    if "path" not in payload:
        return ApprovalActionSet(
            enabled=("allow-once", "remember", "deny", "why", "freeze"),
            disabled=("narrow",),
            confirm_required=False,
        )
    return ApprovalActionSet(
        enabled=("allow-once", "remember", "narrow", "deny", "why", "freeze"),
        disabled=(),
        confirm_required=False,
    )


def redacted_payload(payload: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
    return {str(key): _redacted_value(str(key), value) for key, value in payload.items()}


def safe_payload_summary(payload: Mapping[str, JsonValue]) -> str:
    for key in _PRIMARY_PAYLOAD_KEYS:
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return "{0}={1}".format(key, redact_secret_spans(value)[:160])
    return json.dumps(redacted_payload(payload), ensure_ascii=False, sort_keys=True)[:160]


def _redacted_value(key: str, value: JsonValue) -> JsonValue:
    if _is_sensitive_key(key):
        return "[redacted-secret]"
    match value:
        case str() as text:
            return redact_secret_spans(text)
        case list() as items:
            return [_redacted_value(key, item) for item in items]
        case dict() as mapping:
            return {str(child_key): _redacted_value(str(child_key), item) for child_key, item in mapping.items()}
        case _:
            return value


def _is_sensitive_key(key: str) -> bool:
    normalized = key.strip().lower().replace("-", "_")
    parts = frozenset(part for part in normalized.split("_") if part)
    return (
        normalized in _SENSITIVE_KEYS
        or bool(parts & _SENSITIVE_KEYS)
        or normalized.endswith("_token")
        or normalized.endswith("_secret")
    )
