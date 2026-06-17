from __future__ import annotations

from datetime import datetime, timezone

from siglum.status_runtime import (
    approval_queue_status_counts,
    grant_status_counts,
    host_readiness_summary,
    operator_inbox_summary,
    replay_authorization_status_counts,
)
from siglum.trust_loop_runtime import (
    FlightRecorder,
    SQLiteApprovalQueue,
    SQLiteControlPlaneStore,
    SQLiteEvidenceLedger,
)

from .detail import pending_card_views
from .fleet import (
    FleetRow,
    fleet_live_label,
    heartbeat_fleet,
    observed_fleet,
)
from .health import (
    decision_mix,
    detector_label,
    normal_activity_label,
    observer_detail_label,
    observer_label,
    soak_label,
    top_weekly_ask_label,
    weekly_asks_label,
)
from .incident import incident_view
from .ledger_tail import attention_ledger
from .snapshot import TuiSnapshot


def build_snapshot(state) -> TuiSnapshot:
    store = SQLiteControlPlaneStore(state.state_path)
    recorder = FlightRecorder(SQLiteEvidenceLedger(state.ledger_path))
    now = datetime.now(timezone.utc)
    records = tuple(recorder.ledger.records())
    queue = SQLiteApprovalQueue(store)
    ask_cards = pending_card_views(queue=queue, store=store, records=records, now=now)
    grants = grant_status_counts(state.load_grants().all(), now_epoch=int(now.timestamp()))
    replay = replay_authorization_status_counts(store, now=now)
    queue_counts = approval_queue_status_counts(store, now=now)
    inbox = operator_inbox_summary(queue_counts)
    readiness = host_readiness_summary(records, store)
    heartbeat_rows = heartbeat_fleet(store, now=now)
    chain_ok = recorder.ledger.verify_chain().ok
    return TuiSnapshot(
        home=str(state.root),
        chain_ok=chain_ok,
        coverage_label=readiness.coverage_label,
        detector_label=detector_label(readiness.detector),
        soak_label=soak_label(readiness.soak),
        decision_mix=decision_mix(records),
        ask_cards=ask_cards,
        fleet_rows=_merged_fleet(heartbeat_rows, observed_fleet(records, now=now)),
        live_label=fleet_live_label(heartbeat_rows),
        ledger_lines=attention_ledger(records),
        active_grants=grants["active"],
        active_replay_tokens=replay["active"],
        pending_asks=inbox["pending_asks"],
        normal_activity_label=normal_activity_label(records),
        independent_coverage_label=readiness.independent_coverage_label,
        observer_label=observer_label(readiness.independent_detector),
        observer_detail_label=observer_detail_label(readiness.independent_detector),
        asks_week_label=weekly_asks_label(records, now=now),
        top_ask_label=top_weekly_ask_label(records, now=now),
        incident=incident_view(
            store,
            chain_ok=chain_ok,
            independent_detector=readiness.independent_detector,
        ),
    )


def _merged_fleet(
    heartbeat_rows: tuple[FleetRow, ...], observed_rows: tuple[FleetRow, ...]
) -> tuple[FleetRow, ...]:
    live_keys = {(row.host, row.run_id) for row in heartbeat_rows}
    return heartbeat_rows + tuple(
        row for row in observed_rows if (row.host, row.run_id) not in live_keys
    )
