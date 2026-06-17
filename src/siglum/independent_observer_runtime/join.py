from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Final

from pydantic import JsonValue, ValidationError

from .models import (
    KIND_INDEPENDENT_OBSERVATION,
    META_CAPABILITIES,
    IndependentObservation,
    IndependentObservationReport,
    ObserverJoinReason,
    ObserverUnknownReason,
)

_CAPABILITY_EQUIVALENTS: Final = {
    "net.connect": frozenset({"net.connect", "web.fetch", "terminal.run.external"}),
}


@dataclass(frozen=True, slots=True)
class _GovernedObservation:
    host: str
    run_id: str
    capability_id: str
    session_id: str | None
    process_id: int | None
    action_hash: str | None
    target_hash: str | None
    observed_at: str | None


def compare_independent_observations(
    records: tuple[dict[str, JsonValue], ...],
) -> IndependentObservationReport:
    governed_observations = _governed_observations(records)
    observations = _observations(records)
    meta_reason_counts = _meta_reason_counts(records)
    join_reason_counts: dict[str, int] = {}
    bypasses: list[IndependentObservation] = []
    for observation in observations:
        reason = _join_reason(observation, governed_observations)
        join_reason_counts[reason] = join_reason_counts.get(reason, 0) + 1
        if reason != "matched":
            bypasses.append(observation)
    governed = len(observations) - len(bypasses)
    observed = len(observations)
    meta_observed = sum(meta_reason_counts.values())
    total_observed = observed + meta_observed
    return IndependentObservationReport(
        status=_status(observed=observed, bypasses=len(bypasses)),
        observed=observed,
        governed=governed,
        bypass_count=len(bypasses),
        bypasses=tuple(bypasses),
        meta_observed=meta_observed,
        total_observed=total_observed,
        unknown_reason=_unknown_reason(observed=observed, total_observed=total_observed),
        unmatched_count=len(bypasses),
        join_reason_counts=join_reason_counts,
        meta_reason_counts=meta_reason_counts,
    )


def stable_observation_hash(value: str) -> str:
    normalized = " ".join(value.strip().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:24]


def _observations(records: tuple[dict[str, JsonValue], ...]) -> tuple[IndependentObservation, ...]:
    rows: list[IndependentObservation] = []
    for record in records:
        if str(record.get("kind", "")) != KIND_INDEPENDENT_OBSERVATION:
            continue
        try:
            observation = IndependentObservation.model_validate(_payload(record))
            if observation.capability_id not in META_CAPABILITIES:
                rows.append(observation)
        except ValidationError:
            continue
    return tuple(rows)


def _meta_reason_counts(records: tuple[dict[str, JsonValue], ...]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for record in records:
        if str(record.get("kind", "")) != KIND_INDEPENDENT_OBSERVATION:
            continue
        try:
            observation = IndependentObservation.model_validate(_payload(record))
        except ValidationError:
            continue
        if observation.capability_id in META_CAPABILITIES:
            counts[observation.capability_id] = counts.get(observation.capability_id, 0) + 1
    return counts


def _governed_observations(
    records: tuple[dict[str, JsonValue], ...],
) -> tuple[_GovernedObservation, ...]:
    rows: list[_GovernedObservation] = []
    for record in records:
        if str(record.get("kind", "")) != "gate_observation":
            continue
        payload = _payload(record)
        if payload.get("governed") is not True:
            continue
        host = _text(payload.get("host"))
        run_id = _text(record.get("run_id"))
        capability_id = _text(payload.get("capability_id"))
        if host is None or run_id is None or capability_id is None:
            continue
        rows.append(
            _GovernedObservation(
                host=host,
                run_id=run_id,
                capability_id=capability_id,
                session_id=_text(payload.get("session_id")),
                process_id=_int_or_none(payload.get("process_id")),
                action_hash=_text(payload.get("action_hash")),
                target_hash=_text(payload.get("target_hash")),
                observed_at=_text(payload.get("observed_at")),
            )
        )
    return tuple(rows)


def _join_reason(
    observation: IndependentObservation,
    governed_observations: tuple[_GovernedObservation, ...],
) -> ObserverJoinReason:
    candidates = [
        governed
        for governed in governed_observations
        if (observation.host, observation.run_id) == (governed.host, governed.run_id)
    ]
    if not candidates:
        return "no_governed_candidate"
    candidates = [
        governed
        for governed in candidates
        if governed.capability_id in _matching_capabilities(observation.capability_id)
    ]
    if not candidates:
        return "capability_mismatch"
    candidates = [
        governed
        for governed in candidates
        if governed.session_id is None or observation.session_id == governed.session_id
    ]
    if not candidates:
        return "session_mismatch"
    candidates = [
        governed
        for governed in candidates
        if governed.process_id is None or observation.process_id == governed.process_id
    ]
    if not candidates:
        return "process_mismatch"
    candidates = [
        governed
        for governed in candidates
        if governed.action_hash is None or _action_hash(observation) == governed.action_hash
    ]
    if not candidates:
        return "action_mismatch"
    candidates = [
        governed
        for governed in candidates
        if governed.target_hash is None or _target_hash(observation) == governed.target_hash
    ]
    if not candidates:
        return "target_mismatch"
    if not any(
        governed.observed_at is None
        or _within_window(observation.observed_at, governed.observed_at)
        for governed in candidates
    ):
        return "time_window_mismatch"
    return "matched"


def _status(*, observed: int, bypasses: int) -> str:
    if observed == 0:
        return "unknown"
    if bypasses > 0:
        return "bypass_detected"
    return "clear"


def _unknown_reason(*, observed: int, total_observed: int) -> ObserverUnknownReason | None:
    if observed > 0:
        return None
    if total_observed == 0:
        return "no_independent_observations"
    if total_observed > 0:
        return "meta_only_observations"
    return "no_eligible_observation"


def _matching_capabilities(capability_id: str) -> frozenset[str]:
    return _CAPABILITY_EQUIVALENTS.get(capability_id, frozenset({capability_id}))


def _payload(record: dict[str, JsonValue]) -> dict[str, JsonValue]:
    try:
        parsed: JsonValue = json.loads(str(record.get("payload_json", "{}")))
    except json.JSONDecodeError:
        return {}
    return {str(key): value for key, value in parsed.items()} if isinstance(parsed, dict) else {}


def _text(value: JsonValue | None) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _int_or_none(value: JsonValue | None) -> int | None:
    return value if isinstance(value, int) else None


def _action_hash(observation: IndependentObservation) -> str:
    return observation.action_hash or stable_observation_hash(observation.action)


def _target_hash(observation: IndependentObservation) -> str:
    return observation.target_hash or stable_observation_hash(observation.target)


def _within_window(observed_at: str, governed_at: str, *, seconds: float = 10.0) -> bool:
    observed = _parse_time(observed_at)
    governed = _parse_time(governed_at)
    if observed is None or governed is None:
        return True
    return abs((observed - governed).total_seconds()) <= seconds


def _parse_time(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
