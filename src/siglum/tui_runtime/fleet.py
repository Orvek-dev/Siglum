from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Mapping

from pydantic import JsonValue

from siglum.heartbeat_runtime import heartbeat_views
from siglum.trust_loop_runtime import SQLiteControlPlaneStore


@dataclass(frozen=True, slots=True)
class FleetRow:
    host: str
    run_id: str
    capability_id: str
    surface: str
    status: str
    observer_label: str
    age_label: str


def observed_fleet(records: tuple[dict[str, JsonValue], ...], *, now: datetime) -> tuple[FleetRow, ...]:
    latest: dict[tuple[str, str], FleetRow] = {}
    verified_keys = _independent_observation_keys(records)
    for record in records:
        if str(record.get("kind", "")) != "gate_observation":
            continue
        payload = _payload(record)
        host = _text(payload.get("host"), "unknown")
        run_id = str(record.get("run_id", "run.unknown"))
        key = (host, run_id)
        observer_key = (host, run_id, _text(payload.get("capability_id"), "unknown"))
        latest[key] = FleetRow(
            host=host,
            run_id=run_id,
            capability_id=_text(payload.get("capability_id"), "unknown"),
            surface=_text(payload.get("surface"), "unknown"),
            status="observed",
            observer_label=(
                "observer verified"
                if observer_key in verified_keys
                else "observer unverified"
            ),
            age_label=_age_label(str(record.get("created_at", "")), now=now),
        )
    rows = sorted(latest.values(), key=lambda row: (row.host, row.run_id))
    return tuple(rows)


def heartbeat_fleet(
    store: SQLiteControlPlaneStore, *, now: datetime
) -> tuple[FleetRow, ...]:
    rows = []
    for view in heartbeat_views(store, now=now):
        heartbeat = view.heartbeat
        rows.append(
            FleetRow(
                host=heartbeat.host,
                run_id=heartbeat.run_id,
                capability_id=heartbeat.capability_id,
                surface=heartbeat.surface,
                status=view.display_status,
                observer_label="observer heartbeat",
                age_label=_heartbeat_age_label(view.age_seconds, view.display_status),
            )
        )
    return tuple(rows)


def fleet_observer_summary(rows: tuple[FleetRow, ...]) -> str:
    verified = sum(1 for row in rows if row.observer_label == "observer verified")
    unverified = sum(1 for row in rows if row.observer_label == "observer unverified")
    if verified == 0 and unverified == 0:
        return "observer summary: none"
    return "observer verified {0}; observer unverified {1}".format(verified, unverified)


def fleet_capability_summary(rows: tuple[FleetRow, ...]) -> str:
    capabilities = sorted({row.capability_id for row in rows})
    return "capabilities: {0}".format(", ".join(capabilities) or "none")


def fleet_status_summary(rows: tuple[FleetRow, ...]) -> str:
    statuses = sorted({row.status for row in rows})
    return "statuses: {0}".format(", ".join(statuses) or "none")


def fleet_live_label(heartbeat_rows: tuple[FleetRow, ...]) -> str:
    live = sum(1 for row in heartbeat_rows if row.status != "stale")
    return "live {0}".format(live)


def _payload(record: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
    try:
        parsed = json.loads(str(record.get("payload_json", "{}")))
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _age_label(created_at: str, *, now: datetime) -> str:
    try:
        created = datetime.fromisoformat(created_at)
    except ValueError:
        return "last observed ?"
    if created.tzinfo is None:
        created = created.replace(tzinfo=now.tzinfo)
    seconds = max(0, int((now - created).total_seconds()))
    if seconds < 120:
        return "last observed {0}s".format(seconds)
    return "stale {0}m".format(seconds // 60)


def _text(value: JsonValue | None, default: str) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else default


def _independent_observation_keys(
    records: tuple[dict[str, JsonValue], ...]
) -> frozenset[tuple[str, str, str]]:
    keys: set[tuple[str, str, str]] = set()
    for record in records:
        if str(record.get("kind", "")) != "independent_observation":
            continue
        payload = _payload(record)
        keys.add(
            (
                _text(payload.get("host"), "unknown"),
                _text(payload.get("run_id"), str(record.get("run_id", "run.unknown"))),
                _text(payload.get("capability_id"), "unknown"),
            )
        )
    return frozenset(keys)


def _heartbeat_age_label(age_seconds: int, status: str) -> str:
    if status == "stale":
        return "stale {0}m".format(max(1, age_seconds // 60))
    return "live {0}s".format(age_seconds)
