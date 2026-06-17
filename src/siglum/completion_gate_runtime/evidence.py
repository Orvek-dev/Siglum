from __future__ import annotations

import json

from pydantic import JsonValue

from siglum.trust_loop_runtime.flight_recorder import (
    KIND_DECISION_RECEIPT,
    KIND_EXECUTION_OUTCOME,
)


def payload_with_ledger_recorded_commands(
    payload: dict[str, JsonValue],
    records: tuple[dict[str, JsonValue], ...],
) -> dict[str, JsonValue]:
    session_id = _text(payload.get("session_id"))
    commands = ledger_recorded_commands(records, session_id=session_id)
    merged = dict(payload)
    merged["siglum_recorded_commands"] = list(commands)
    return merged


def ledger_recorded_commands(
    records: tuple[dict[str, JsonValue], ...],
    *,
    session_id: str | None,
) -> tuple[str, ...]:
    successful_receipts = _successful_receipts(records)
    rows: list[str] = []
    for record in records:
        if str(record.get("kind", "")) != KIND_DECISION_RECEIPT:
            continue
        receipt_id = _text(record.get("record_id"))
        if receipt_id is None or receipt_id not in successful_receipts:
            continue
        payload = _payload(record)
        if session_id is not None and _text(payload.get("session_id")) != session_id:
            continue
        capability_id = _text(payload.get("capability_id")) or ""
        if not capability_id.startswith("terminal.run."):
            continue
        args = payload.get("args")
        command = _text(args.get("command")) if isinstance(args, dict) else None
        if command is not None:
            rows.append(command)
    return tuple(dict.fromkeys(rows))


def _successful_receipts(records: tuple[dict[str, JsonValue], ...]) -> set[str]:
    receipts: set[str] = set()
    for record in records:
        if str(record.get("kind", "")) != KIND_EXECUTION_OUTCOME:
            continue
        payload = _payload(record)
        if payload.get("status") != "success":
            continue
        for parent in payload.get("caused_by", []) or []:
            if isinstance(parent, str) and parent.strip():
                receipts.add(parent.strip())
    return receipts


def _payload(record: dict[str, JsonValue]) -> dict[str, JsonValue]:
    try:
        loaded: JsonValue = json.loads(str(record.get("payload_json", "{}")))
    except json.JSONDecodeError:
        return {}
    return {str(key): value for key, value in loaded.items()} if isinstance(loaded, dict) else {}


def _text(value: JsonValue | None) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None
