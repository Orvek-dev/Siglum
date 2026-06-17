from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationInfo, field_validator

from siglum.trust_loop_runtime.models import require_text

KIND_INDEPENDENT_OBSERVATION = "independent_observation"
META_CAPABILITIES = frozenset({"process.observe", "process.socket"})

DetectorStatus = Literal["unknown", "clear", "bypass_detected"]
ObserverUnknownReason = Literal[
    "no_independent_observations",
    "meta_only_observations",
    "no_eligible_observation",
]
ObserverJoinReason = Literal[
    "matched",
    "no_governed_candidate",
    "capability_mismatch",
    "session_mismatch",
    "process_mismatch",
    "action_mismatch",
    "target_mismatch",
    "time_window_mismatch",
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
    unmatched_count: int = 0
    join_reason_counts: dict[str, int] = Field(default_factory=dict)
    meta_reason_counts: dict[str, int] = Field(default_factory=dict)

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
            "unmatched_count": self.unmatched_count,
            "join_reason_counts": self.join_reason_counts,
            "meta_reason_counts": self.meta_reason_counts,
        }
