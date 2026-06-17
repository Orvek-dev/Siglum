from __future__ import annotations

from siglum.trust_loop_runtime import SQLiteEvidenceLedger
from siglum.trust_loop_runtime.ledger import LedgerEvent

from .join import compare_independent_observations, stable_observation_hash
from .models import (
    KIND_INDEPENDENT_OBSERVATION,
    IndependentObservation,
    IndependentObservationReport,
)


def record_independent_observation(
    ledger: SQLiteEvidenceLedger, observation: IndependentObservation
) -> LedgerEvent:
    return ledger.append(
        kind=KIND_INDEPENDENT_OBSERVATION,
        run_id=observation.run_id,
        payload=observation.model_dump(mode="json"),
    )


__all__ = [
    "IndependentObservation",
    "IndependentObservationReport",
    "KIND_INDEPENDENT_OBSERVATION",
    "compare_independent_observations",
    "record_independent_observation",
    "stable_observation_hash",
]
