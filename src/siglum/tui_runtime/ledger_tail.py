from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Mapping

from pydantic import JsonValue


@dataclass(frozen=True, slots=True)
class LedgerLine:
    created_at: str
    status: str
    host: str
    capability_id: str
    reason: str


def attention_ledger(records: tuple[dict[str, JsonValue], ...], *, limit: int = 6) -> tuple[LedgerLine, ...]:
    lines: list[LedgerLine] = []
    for record in reversed(records):
        line = _line_from_record(record)
        if line is None:
            continue
        lines.append(line)
        if len(lines) >= limit:
            break
    return tuple(lines)


def _line_from_record(record: Mapping[str, JsonValue]) -> LedgerLine | None:
    payload = _payload(record)
    kind = str(record.get("kind", ""))
    if kind == "decision_receipt":
        decision = str(payload.get("decision", ""))
        if decision not in {"ask", "deny"}:
            return None
        return LedgerLine(
            created_at=_time_fragment(record),
            status=decision,
            host=str(payload.get("host", "?")),
            capability_id=str(payload.get("capability_id", "?")),
            reason=str(payload.get("reason", ""))[:48],
        )
    if kind == "gate_observation" and payload.get("governed") is False:
        return LedgerLine(
            created_at=_time_fragment(record),
            status="bypass",
            host=str(payload.get("host", "?")),
            capability_id=str(payload.get("capability_id", "?")),
            reason="ungoverned observation",
        )
    if kind == "execution_outcome" and payload.get("status") in {"failure", "error"}:
        return LedgerLine(
            created_at=_time_fragment(record),
            status=str(payload.get("status", "")),
            host="? ",
            capability_id="-",
            reason=str(payload.get("notes", ""))[:48],
        )
    return None


def _payload(record: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
    try:
        parsed = json.loads(str(record.get("payload_json", "{}")))
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _time_fragment(record: Mapping[str, JsonValue]) -> str:
    created = str(record.get("created_at", ""))
    return created[11:19] if len(created) >= 19 else "?:??:??"
