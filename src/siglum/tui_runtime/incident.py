from __future__ import annotations

from dataclasses import dataclass

from siglum.status_runtime.readiness import DetectorSummary
from siglum.trust_loop_runtime import SQLiteControlPlaneStore


@dataclass(frozen=True, slots=True)
class IncidentView:
    kind: str
    headline: str
    detail: str
    remedy: str


def incident_view(
    store: SQLiteControlPlaneStore,
    *,
    chain_ok: bool,
    independent_detector: DetectorSummary,
) -> IncidentView | None:
    freeze_reason = store.kv_get("operator.freeze_reason")
    if freeze_reason is not None:
        return IncidentView(
            kind="frozen",
            headline="FROZEN",
            detail="new decisions are denied: {0}".format(freeze_reason),
            remedy="release: siglum freeze --release",
        )
    if not chain_ok:
        return IncidentView(
            kind="chain_broken",
            headline="CHAIN BROKEN",
            detail="evidence ledger hash chain failed verification",
            remedy="stop hosts and inspect: siglum status",
        )
    if independent_detector.status == "bypass_detected":
        return IncidentView(
            kind="bypass_detected",
            headline="BYPASS DETECTED",
            detail="independent observer saw {0} ungoverned action(s)".format(
                independent_detector.bypass_count
            ),
            remedy="freeze affected host and inspect observer join",
        )
    return None
