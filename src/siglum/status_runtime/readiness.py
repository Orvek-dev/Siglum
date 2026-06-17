from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Final, Literal, Mapping

from pydantic import JsonValue

from siglum.independent_observer_runtime import compare_independent_observations
from siglum.trust_loop_runtime import SQLiteControlPlaneStore

SoakStatus = Literal["unknown", "running", "passed", "failed"]
_SOAK_EVIDENCE_KEY: Final = "host_readiness:soak"


@dataclass(frozen=True, slots=True)
class DetectorSummary:
    status: str
    observed: int
    governed: int
    bypass_count: int
    meta_observed: int = 0
    total_observed: int = 0
    unknown_reason: str | None = None
    unmatched_count: int = 0
    join_reason_counts: dict[str, int] | None = None
    meta_reason_counts: dict[str, int] | None = None

    def to_payload(self) -> dict[str, JsonValue]:
        return {
            "status": self.status,
            "observed": self.observed,
            "governed": self.governed,
            "bypass_count": self.bypass_count,
            "meta_observed": self.meta_observed,
            "total_observed": self.total_observed,
            "unknown_reason": self.unknown_reason,
            "unmatched_count": self.unmatched_count,
            "join_reason_counts": self.join_reason_counts or {},
            "meta_reason_counts": self.meta_reason_counts or {},
        }


@dataclass(frozen=True, slots=True)
class SoakEvidence:
    status: SoakStatus
    observed_hours: int
    required_hours: int
    source: str
    updated_at: str

    def to_payload(self) -> dict[str, JsonValue]:
        return {
            "status": self.status,
            "observed_hours": self.observed_hours,
            "required_hours": self.required_hours,
            "source": self.source,
            "updated_at": self.updated_at,
        }


@dataclass(frozen=True, slots=True)
class HostReadinessSummary:
    coverage_label: str
    detector: DetectorSummary
    self_reported_detector: DetectorSummary
    independent_detector: DetectorSummary
    independent_coverage_label: str
    soak: SoakEvidence

    def to_payload(self) -> dict[str, JsonValue]:
        return {
            "coverage_label": self.coverage_label,
            "detector": self.detector.to_payload(),
            "self_reported_detector": self.self_reported_detector.to_payload(),
            "independent_detector": self.independent_detector.to_payload(),
            "independent_coverage_label": self.independent_coverage_label,
            "soak": self.soak.to_payload(),
        }


def host_readiness_summary(
    records: tuple[dict[str, JsonValue], ...], store: SQLiteControlPlaneStore
) -> HostReadinessSummary:
    detector = _self_reported_detector_summary(records)
    independent = _independent_detector_summary(records)
    return HostReadinessSummary(
        coverage_label=_coverage_label(detector),
        detector=detector,
        self_reported_detector=detector,
        independent_detector=independent,
        independent_coverage_label=_independent_coverage_label(independent),
        soak=load_soak_evidence(store),
    )


def save_soak_evidence(
    store: SQLiteControlPlaneStore,
    *,
    status: SoakStatus,
    observed_hours: int,
    required_hours: int,
    source: str,
) -> SoakEvidence:
    evidence = SoakEvidence(
        status=status,
        observed_hours=max(0, observed_hours),
        required_hours=max(0, required_hours),
        source=source,
        updated_at=datetime.now(timezone.utc).isoformat(),
    )
    store.kv_set(_SOAK_EVIDENCE_KEY, json.dumps(evidence.to_payload(), sort_keys=True))
    return evidence


def load_soak_evidence(store: SQLiteControlPlaneStore) -> SoakEvidence:
    raw = store.kv_get(_SOAK_EVIDENCE_KEY)
    if raw is None:
        return _unknown_soak()
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return _unknown_soak()
    if not isinstance(parsed, dict):
        return _unknown_soak()
    return _soak_from_mapping(parsed)


def _self_reported_detector_summary(records: tuple[dict[str, JsonValue], ...]) -> DetectorSummary:
    observed = 0
    governed = 0
    bypass = 0
    for record in records:
        if str(record.get("kind", "")) != "gate_observation":
            continue
        payload = _payload(record)
        observed += 1
        if payload.get("governed") is True:
            governed += 1
        elif payload.get("governed") is False:
            bypass += 1
    status = _detector_status(observed=observed, bypass=bypass)
    return DetectorSummary(status=status, observed=observed, governed=governed, bypass_count=bypass)


def _independent_detector_summary(records: tuple[dict[str, JsonValue], ...]) -> DetectorSummary:
    report = compare_independent_observations(records)
    return DetectorSummary(
        status=report.status,
        observed=report.observed,
        governed=report.governed,
        bypass_count=report.bypass_count,
        meta_observed=report.meta_observed,
        total_observed=report.total_observed,
        unknown_reason=report.unknown_reason,
        unmatched_count=report.unmatched_count,
        join_reason_counts=report.join_reason_counts,
        meta_reason_counts=report.meta_reason_counts,
    )


def _detector_status(*, observed: int, bypass: int) -> str:
    if observed == 0:
        return "unknown"
    if bypass > 0:
        return "bypass_detected"
    return "clear"


def _coverage_label(detector: DetectorSummary) -> str:
    if detector.observed == 0:
        return "coverage unknown"
    pct = int(round((detector.governed / detector.observed) * 100))
    return "coverage {0}% ({1}/{2})".format(pct, detector.governed, detector.observed)


def _independent_coverage_label(detector: DetectorSummary) -> str:
    if detector.observed == 0:
        return "independent coverage unknown"
    pct = int(round((detector.governed / detector.observed) * 100))
    return "independent coverage {0}% ({1}/{2})".format(
        pct, detector.governed, detector.observed
    )


def _soak_from_mapping(payload: Mapping[str, JsonValue]) -> SoakEvidence:
    status = payload.get("status")
    if status not in {"running", "passed", "failed"}:
        return _unknown_soak()
    return SoakEvidence(
        status=status,
        observed_hours=_int_value(payload.get("observed_hours")),
        required_hours=_int_value(payload.get("required_hours")),
        source=_text(payload.get("source"), "unknown"),
        updated_at=_text(payload.get("updated_at"), ""),
    )


def _unknown_soak() -> SoakEvidence:
    return SoakEvidence(
        status="unknown",
        observed_hours=0,
        required_hours=0,
        source="none",
        updated_at="",
    )


def _payload(record: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
    try:
        parsed = json.loads(str(record.get("payload_json", "{}")))
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _int_value(value: JsonValue | None) -> int:
    return value if isinstance(value, int) and value >= 0 else 0


def _text(value: JsonValue | None, default: str) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else default
