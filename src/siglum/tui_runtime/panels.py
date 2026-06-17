from __future__ import annotations

from rich.console import Console, Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .fleet import (
    fleet_capability_summary,
    fleet_observer_summary,
    fleet_status_summary,
)
from .incident import IncidentView
from .snapshot import TuiSnapshot


def render_snapshot(snapshot: TuiSnapshot, console: Console) -> None:
    if snapshot.incident is not None:
        console.print(_incident_panel(snapshot.incident))
    console.print(_header(snapshot))
    body = Table.grid(expand=True)
    body.add_column(ratio=1)
    body.add_column(ratio=1)
    body.add_row(_fleet_panel(snapshot), _detail_panel(snapshot))
    console.print(body)
    console.print(_asks_table(snapshot))
    console.print(Text(_operator_commands(snapshot)))
    console.print(_ledger_table(snapshot))
    console.print(Text(snapshot.normal_activity_label))
    console.print(Text("actions: [a]llow once  [m]remember  [n]arrow  [d]eny  [w]hy  [K]freeze"))


def _header(snapshot: TuiSnapshot) -> Panel:
    status = Table.grid(expand=True)
    status.add_column()
    status.add_column(justify="right")
    status.add_row(
        "AUTO {0}  NOTIFY {1}  ASK {2}  DENY {3}  GRANTS {4}  REPLAY {5}".format(
            snapshot.decision_mix.get("auto", 0),
            snapshot.decision_mix.get("notify", 0),
            snapshot.decision_mix.get("ask", 0),
            snapshot.decision_mix.get("deny", 0),
            snapshot.active_grants,
            snapshot.active_replay_tokens,
        ),
        "{0}  {1}  {2}  {3}  chain {4}  pending asks {5}".format(
            snapshot.coverage_label,
            snapshot.detector_label,
            snapshot.soak_label,
            snapshot.live_label,
            "ok" if snapshot.chain_ok else "broken",
            snapshot.pending_asks,
        ),
    )
    status.add_row(
        "{0}  {1}".format(
            snapshot.independent_coverage_label,
            snapshot.observer_label,
        ),
        snapshot.top_ask_label,
    )
    status.add_row(snapshot.observer_detail_label, snapshot.asks_week_label)
    return Panel(status, title="SIGLUM CONTROL TOWER", subtitle=snapshot.home)


def _incident_panel(incident: IncidentView) -> Panel:
    body = Text(
        "{0}\n{1}\n{2}".format(
            incident.headline,
            incident.detail,
            incident.remedy,
        )
    )
    return Panel(body, title="INCIDENT")


def _fleet_panel(snapshot: TuiSnapshot) -> Panel:
    table = Table(title="FLEET", expand=True)
    for column in ("host", "run/session", "status", "capability", "observer", "age"):
        table.add_column(column)
    for row in snapshot.fleet_rows:
        table.add_row(
            row.host,
            row.run_id,
            row.status,
            row.capability_id,
            row.observer_label,
            row.age_label,
        )
    empty_label = Text("")
    if not snapshot.fleet_rows:
        empty_label = Text("no observations")
    observed_runs = ", ".join(row.run_id for row in snapshot.fleet_rows) or "none"
    return Panel(
        Group(
            table,
            empty_label,
            Text("observed runs: {0}".format(observed_runs)),
            Text(fleet_capability_summary(snapshot.fleet_rows)),
            Text(fleet_status_summary(snapshot.fleet_rows)),
            Text(fleet_observer_summary(snapshot.fleet_rows)),
        ),
        title="FLEET",
    )


def _detail_panel(snapshot: TuiSnapshot) -> Panel:
    if not snapshot.ask_cards:
        return Panel(Text("No pending ASK. Select an ASK to inspect details."), title="DETAIL")
    card = snapshot.ask_cards[0]
    body = "\n".join(
        (
            "ASK {0}".format(card.short_id),
            "host {0} / session {1}".format(card.host, card.session_id),
            "what {0}".format(card.capability_id),
            "scope {0}".format(card.scope),
            "payload {0}".format(card.payload_summary),
            "payload safe {0}".format(card.payload_detail),
            "risk {0}".format(card.risk),
            "undo {0}".format(card.undo),
            "why {0}".format(card.why),
            "precedent {0}".format(card.precedent),
            "effect {0}".format(card.effect),
            "confirm required {0}".format(str(card.actions.confirm_required).lower()),
            "legal {0}".format(", ".join(card.actions.enabled)),
            "disabled {0}".format(", ".join(card.actions.disabled) or "-"),
            "once siglum approve --parked {0}".format(card.parked_action_id),
            "remember siglum approve --parked {0} --remember".format(card.parked_action_id),
            "narrow siglum approve --parked {0} --narrow-path <path>".format(card.parked_action_id),
            "deny siglum approve --parked {0} --deny".format(card.parked_action_id),
            "freeze siglum freeze --reason incident",
            "why policy/envelope gate; run `siglum why --parked {0}`".format(card.parked_action_id),
        )
    )
    return Panel(Text(body), title="DETAIL")


def _asks_table(snapshot: TuiSnapshot) -> Table:
    table = Table(title="ASKS ({0})".format(snapshot.pending_asks), expand=True)
    for column in ("short", "host/session", "capability", "risk", "effect", "age"):
        table.add_column(column)
    for card in snapshot.ask_cards:
        table.add_row(
            card.short_id,
            "{0}/{1}".format(card.host, card.session_id),
            card.capability_id,
            "{0}/{1}".format(card.risk, card.reversibility),
            card.effect,
            card.age_label,
        )
    if not snapshot.ask_cards:
        table.add_row("-", "-", "no pending approvals", "-", "-", "-")
    return table


def _ledger_table(snapshot: TuiSnapshot) -> Table:
    table = Table(title="LEDGER snapshot (r refresh)", expand=True)
    for column in ("time", "status", "host", "capability", "reason"):
        table.add_column(column)
    for line in snapshot.ledger_lines:
        table.add_row(line.created_at, line.status, line.host, line.capability_id, line.reason)
    if not snapshot.ledger_lines:
        table.add_row("-", "-", "-", "no attention events", "-")
    return table


def _operator_commands(snapshot: TuiSnapshot) -> str:
    if not snapshot.ask_cards:
        return "operator commands: none"
    card = snapshot.ask_cards[0]
    return "\n".join(
        (
            "operator commands:",
            "once siglum approve --parked {0}".format(card.parked_action_id),
            "remember siglum approve --parked {0} --remember".format(card.parked_action_id),
            "narrow siglum approve --parked {0} --narrow-path <path>".format(card.parked_action_id),
            "deny siglum approve --parked {0} --deny".format(card.parked_action_id),
            "freeze siglum freeze --reason incident",
        )
    )
