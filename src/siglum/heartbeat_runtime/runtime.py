from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict, ValidationError, ValidationInfo, field_validator

from siglum.trust_loop_runtime import SQLiteControlPlaneStore
from siglum.trust_loop_runtime.models import require_text

HeartbeatStatus = Literal["running", "blocked", "idle"]
_HEARTBEATS_KEY: Final = "fleet:heartbeats"


class HostHeartbeat(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    host: str
    session_id: str
    run_id: str
    capability_id: str
    surface: str
    status: HeartbeatStatus
    last_seen_at: str

    @field_validator("host", "session_id", "run_id", "capability_id", "surface", "last_seen_at")
    @classmethod
    def validate_text(cls, value: str, info: ValidationInfo) -> str:
        return require_text(value, str(info.field_name))


class HeartbeatView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    heartbeat: HostHeartbeat
    age_seconds: int
    display_status: str


def record_heartbeat(store: SQLiteControlPlaneStore, heartbeat: HostHeartbeat) -> HostHeartbeat:
    rows = _load_rows(store)
    rows[_heartbeat_key(heartbeat)] = heartbeat
    store.kv_set(
        _HEARTBEATS_KEY,
        json.dumps(
            {key: row.model_dump(mode="json") for key, row in rows.items()},
            ensure_ascii=False,
            sort_keys=True,
        ),
    )
    return heartbeat


def record_host_heartbeat(
    store: SQLiteControlPlaneStore,
    *,
    host: str,
    session_id: str,
    run_id: str,
    capability_id: str,
    surface: str,
    status: HeartbeatStatus,
    now: datetime | None = None,
) -> HostHeartbeat:
    seen_at = now if now is not None else datetime.now(timezone.utc)
    return record_heartbeat(
        store,
        HostHeartbeat(
            host=host,
            session_id=session_id,
            run_id=run_id,
            capability_id=capability_id,
            surface=surface,
            status=status,
            last_seen_at=seen_at.isoformat(),
        ),
    )


def heartbeat_views(
    store: SQLiteControlPlaneStore, *, now: datetime, stale_after_seconds: int = 30
) -> tuple[HeartbeatView, ...]:
    views: list[HeartbeatView] = []
    for heartbeat in _load_rows(store).values():
        age = _age_seconds(heartbeat.last_seen_at, now=now)
        display_status = "stale" if age > stale_after_seconds else heartbeat.status
        views.append(
            HeartbeatView(
                heartbeat=heartbeat,
                age_seconds=age,
                display_status=display_status,
            )
        )
    return tuple(sorted(views, key=lambda item: (item.heartbeat.host, item.heartbeat.run_id)))


def _load_rows(store: SQLiteControlPlaneStore) -> dict[str, HostHeartbeat]:
    raw = store.kv_get(_HEARTBEATS_KEY)
    if raw is None:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    if not isinstance(parsed, dict):
        return {}
    rows: dict[str, HostHeartbeat] = {}
    for key, value in parsed.items():
        if not isinstance(key, str) or not isinstance(value, dict):
            continue
        try:
            rows[key] = HostHeartbeat.model_validate(value)
        except ValidationError:
            continue
    return rows


def _heartbeat_key(heartbeat: HostHeartbeat) -> str:
    return "{0}:{1}:{2}".format(heartbeat.host, heartbeat.session_id, heartbeat.run_id)


def _age_seconds(value: str, *, now: datetime) -> int:
    try:
        seen = datetime.fromisoformat(value)
    except ValueError:
        return 10**9
    if seen.tzinfo is None:
        seen = seen.replace(tzinfo=now.tzinfo)
    return max(0, int((now - seen).total_seconds()))
