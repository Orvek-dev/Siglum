from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Mapping

from pydantic import JsonValue

from siglum.operator_inbox_runtime import ApprovalActionSet


@dataclass(frozen=True, slots=True)
class ApprovalCardView:
    short_id: str
    parked_action_id: str
    host: str
    session_id: str
    capability_id: str
    risk: str
    reversibility: str
    effect: str
    payload_summary: str
    actions: ApprovalActionSet
    age_label: str
    scope: str = "-"
    undo: str = "unknown"
    why: str = "-"
    precedent: str = "approved 0x"
    payload_detail: str = "{}"


def approval_card_view(card: Mapping[str, JsonValue], *, now: datetime) -> ApprovalCardView:
    return ApprovalCardView(
        short_id=_text(card.get("short_id"), "?"),
        parked_action_id=_text(card.get("parked_action_id"), "?"),
        host=_text(card.get("host"), "?"),
        session_id=_text(card.get("session_id"), "?"),
        capability_id=_text(card.get("capability_id"), "?"),
        risk=_text(card.get("risk"), "?"),
        reversibility=_text(card.get("reversibility"), "?"),
        effect=_text(
            card.get("approval_effect_label"),
            _text(card.get("approval_effect"), _card_effect(card)),
        ),
        payload_summary=_text(card.get("payload_summary"), "{}"),
        actions=ApprovalActionSet(
            enabled=_string_tuple(card.get("legal_actions")),
            disabled=_string_tuple(card.get("disabled_actions")),
            confirm_required=bool(card.get("confirm_required")),
        ),
        age_label=_age_label(_text(card.get("created_at"), ""), now=now),
        scope=_text(card.get("scope"), "-"),
        undo=_text(card.get("undo"), "unknown"),
        why=_text(card.get("why"), "-"),
        precedent=_text(card.get("precedent"), "approved 0x"),
        payload_detail=_text(card.get("payload_detail"), "{}"),
    )


def _card_effect(card: Mapping[str, JsonValue]) -> str:
    nested = card.get("card")
    if not isinstance(nested, dict):
        return "unknown"
    return _text(nested.get("approval_effect"), "unknown")


def _age_label(created_at: str, *, now: datetime) -> str:
    try:
        created = datetime.fromisoformat(created_at)
    except ValueError:
        return "age ?"
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    seconds = max(0, int((now - created).total_seconds()))
    if seconds < 60:
        return "{0}s".format(seconds)
    return "{0}m".format(seconds // 60)


def _string_tuple(value: JsonValue | None) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(item for item in value if isinstance(item, str) and item.strip())


def _text(value: JsonValue | None, default: str) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else default
