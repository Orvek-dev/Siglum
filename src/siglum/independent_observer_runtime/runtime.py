from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict, JsonValue, ValidationError, ValidationInfo, field_validator

from siglum.trust_loop_runtime import SQLiteEvidenceLedger
from siglum.trust_loop_runtime.ledger import LedgerEvent
from siglum.trust_loop_runtime.models import require_text

KIND_INDEPENDENT_OBSERVATION = "independent_observation"
_META_CAPABILITIES: Final = frozenset({"process.observe", "process.socket"})
_CAPABILITY_EQUIVALENTS: Final = {
    "net.connect": frozenset({"net.connect", "web.fetch", "terminal.run.external"}),
}
DetectorStatus = Literal["unknown", "clear", "bypass_detected"]
ObserverUnknownReason = Literal[
    "no_independent_observations",
    "meta_only_observations",
    "no_eligible_observation",
]


class IndependentObservation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    event_id: str
    observed_at: str
    source: str
    host: str
    session_id: str | None = None
    run_id: str
    capability_id: str
    action: str
    target: str = ""
    process_id: int | None = None
    action_hash: str | None = None
    target_hash: str | None = None

    @field_validator("event_id", "observed_at", "source", "host", "run_id", "capability_id", "action")
    @classmethod
    def validate_text(cls, value: str, info: ValidationInfo) -> str:
        return require_text(value, str(info.field_name))


class IndependentObservationReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    status: DetectorStatus
    observed: int
    governed: int
    bypass_count: int
    bypasses: tuple[IndependentObservation, ...] = ()
    meta_observed: int = 0
    total_observed: int = 0
    unknown_reason: ObserverUnknownReason | None = None

    def to_payload(self) -> dict[str, JsonValue]:
        return {
            "status": self.status,
            "observed": self.observed,
            "governed": self.governed,
            "bypass_count": self.bypass_count,
            "bypasses": [item.model_dump(mode="json") for item in self.bypasses],
            "meta_observed": self.meta_observed,
            "total_observed": self.total_observed,
            "unknown_reason": self.unknown_reason,
        }


def record_independent_observation(
    ledger: SQLiteEvidenceLedger, observation: IndependentObservation
) -> LedgerEvent:
    return ledger.append(
        kind=KIND_INDEPENDENT_OBSERVATION,
        run_id=observation.run_id,
        payload=observation.model_dump(mode="json"),
    )


def compare_independent_observations(
    records: tuple[dict[str, JsonValue], ...],
) -> IndependentObservationReport:
    governed_observations = _governed_observations(records)
    observations = _observations(records)
    meta_observed = _meta_observed(records)
    bypasses = tuple(
        item for item in observations if not _matches_any_governed(item, governed_observations)
    )
    governed = len(observations) - len(bypasses)
    observed = len(observations)
    total_observed = observed + meta_observed
    return IndependentObservationReport(
        status=_status(observed=observed, bypasses=len(bypasses)),
        observed=observed,
        governed=governed,
        bypass_count=len(bypasses),
        bypasses=bypasses,
        meta_observed=meta_observed,
        total_observed=total_observed,
        unknown_reason=_unknown_reason(observed=observed, total_observed=total_observed),
    )


def _observations(records: tuple[dict[str, JsonValue], ...]) -> tuple[IndependentObservation, ...]:
    rows: list[IndependentObservation] = []
    for record in records:
        if str(record.get("kind", "")) != KIND_INDEPENDENT_OBSERVATION:
            continue
        try:
            observation = IndependentObservation.model_validate(_payload(record))
            if observation.capability_id not in _META_CAPABILITIES:
                rows.append(observation)
        except ValidationError:
            continue
    return tuple(rows)


def _meta_observed(records: tuple[dict[str, JsonValue], ...]) -> int:
    count = 0
    for record in records:
        if str(record.get("kind", "")) != KIND_INDEPENDENT_OBSERVATION:
            continue
        try:
            observation = IndependentObservation.model_validate(_payload(record))
        except ValidationError:
            continue
        if observation.capability_id in _META_CAPABILITIES:
            count += 1
    return count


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


def _governed_observations(records: tuple[dict[str, JsonValue], ...]) -> tuple[_GovernedObservation, ...]:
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
        if host is not None and run_id is not None and capability_id is not None:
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


def _matches_any_governed(
    observation: IndependentObservation,
    governed_observations: tuple[_GovernedObservation, ...],
) -> bool:
    return any(_matches_governed(observation, governed) for governed in governed_observations)


def _matches_governed(observation: IndependentObservation, governed: _GovernedObservation) -> bool:
    if (observation.host, observation.run_id) != (governed.host, governed.run_id):
        return False
    if governed.capability_id not in _matching_capabilities(observation.capability_id):
        return False
    if governed.session_id is not None and observation.session_id != governed.session_id:
        return False
    if governed.process_id is not None and observation.process_id != governed.process_id:
        return False
    if governed.action_hash is not None and _action_hash(observation) != governed.action_hash:
        return False
    if governed.target_hash is not None and _target_hash(observation) != governed.target_hash:
        return False
    if governed.observed_at is not None and not _within_window(
        observation.observed_at, governed.observed_at
    ):
        return False
    return True


def _status(*, observed: int, bypasses: int) -> DetectorStatus:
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


def _action_hash(observation: IndependentObservation) -> str:
    return observation.action_hash or stable_observation_hash(observation.action)


def _target_hash(observation: IndependentObservation) -> str:
    return observation.target_hash or stable_observation_hash(observation.target)


def stable_observation_hash(value: str) -> str:
    normalized = " ".join(value.strip().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:24]
