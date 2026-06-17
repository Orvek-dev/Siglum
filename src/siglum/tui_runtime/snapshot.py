from __future__ import annotations

from dataclasses import dataclass

from .cards import ApprovalCardView
from .fleet import FleetRow
from .incident import IncidentView
from .ledger_tail import LedgerLine


@dataclass(frozen=True, slots=True)
class TuiSnapshot:
    home: str
    chain_ok: bool
    coverage_label: str
    detector_label: str
    soak_label: str
    live_label: str
    decision_mix: dict[str, int]
    ask_cards: tuple[ApprovalCardView, ...]
    fleet_rows: tuple[FleetRow, ...]
    ledger_lines: tuple[LedgerLine, ...]
    active_grants: int
    active_replay_tokens: int
    pending_asks: int
    normal_activity_label: str
    independent_coverage_label: str
    observer_label: str
    observer_detail_label: str
    asks_week_label: str
    top_ask_label: str
    incident: IncidentView | None
