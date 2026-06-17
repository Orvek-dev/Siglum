from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import assert_never

import typer
from rich.console import Console

from .approval_resolution import latest_pending_parked_id, resolve_parked
from .context import echo_json, state_for_home


class TuiAction(str, Enum):
    approve_once = "approve-once"
    remember = "remember"
    deny = "deny"
    narrow = "narrow"
    freeze = "freeze"


def register_tui_commands(app: typer.Typer) -> None:
    @app.command("tui", help="K9s-style local control tower for status and approvals.")
    def tui(
        once: bool = typer.Option(False, "--once", help="Render once and exit."),
        action: TuiAction | None = typer.Option(None, "--action", help="approve-once | remember | narrow | deny | freeze."),
        parked: str | None = typer.Option(None, "--parked", help="Parked action id for --action."),
        last: bool = typer.Option(False, "--last", help="Use newest pending parked ASK for --action."),
        narrow_path: str | None = typer.Option(None, "--narrow-path", help="Path scope for --action narrow."),
        freeze_reason: str = typer.Option("operator_freeze", "--freeze-reason"),
        home: Path | None = typer.Option(None, "--home"),
    ) -> None:
        if action is not None:
            match action:
                case TuiAction.freeze:
                    echo_json(_freeze(home=home, reason=freeze_reason))
                case TuiAction.narrow:
                    if narrow_path is None:
                        raise typer.BadParameter("--action narrow requires --narrow-path")
                    resolve_parked(
                        _target_parked(parked=parked, last=last, home=home),
                        deny=False,
                        confirm=True,
                        narrow_path=narrow_path,
                        remember=False,
                        remember_hours=8,
                        home=home,
                    )
                case TuiAction.approve_once | TuiAction.remember | TuiAction.deny:
                    resolve_parked(
                        _target_parked(parked=parked, last=last, home=home),
                        deny=action is TuiAction.deny,
                        confirm=True,
                        narrow_path=None,
                        remember=action is TuiAction.remember,
                        remember_hours=8,
                        home=home,
                    )
                case unreachable:
                    assert_never(unreachable)
            return
        _render_once(home=home)
        if once:
            return
        _loop(home=home)


def _target_parked(*, parked: str | None, last: bool, home: Path | None) -> str:
    if parked is not None and last:
        raise typer.BadParameter("use either --parked or --last, not both")
    if parked is not None:
        return parked
    if last:
        return latest_pending_parked_id(home=home)
    raise typer.BadParameter("--action requires --parked or --last")


def _render_once(*, home: Path | None) -> None:
    from siglum.tui_runtime import build_snapshot, render_snapshot

    console = Console(color_system=None, force_terminal=False, width=120)
    render_snapshot(build_snapshot(state_for_home(home)), console)


def _loop(*, home: Path | None) -> None:
    while True:
        command = typer.prompt("siglum", default="r").strip().lower()
        if command in {"q", "quit", "exit"}:
            return
        if command in {"r", "refresh"}:
            _render_once(home=home)
            continue
        if command == "k":
            echo_json(_freeze(home=home, reason="operator_freeze"))
            continue
        if command not in {"a", "o", "m", "n", "d"}:
            typer.echo(
                "commands: a allow once, m remember, n narrow, d deny, K freeze, r refresh, q quit"
            )
            continue
        parked = typer.prompt("parked")
        action = {
            "a": TuiAction.approve_once,
            "o": TuiAction.approve_once,
            "m": TuiAction.remember,
            "n": TuiAction.narrow,
            "d": TuiAction.deny,
        }[command]
        narrow_path = typer.prompt("narrow path") if action is TuiAction.narrow else None
        resolve_parked(
            parked,
            deny=action is TuiAction.deny,
            confirm=True,
            narrow_path=narrow_path,
            remember=action is TuiAction.remember,
            remember_hours=8,
            home=home,
        )


def _freeze(*, home: Path | None, reason: str) -> dict[str, str | bool]:
    from siglum.trust_loop_runtime import (
        FlightRecorder,
        SQLiteControlPlaneStore,
        SQLiteEvidenceLedger,
    )

    state = state_for_home(home)
    store = SQLiteControlPlaneStore(state.state_path)
    recorder = FlightRecorder(SQLiteEvidenceLedger(state.ledger_path))
    store.kv_set("operator.freeze_reason", reason)
    event = recorder.ledger.append(
        kind="operator_freeze",
        run_id="operator.freeze",
        payload={"active": True, "reason": reason},
    )
    return {"active": True, "reason": reason, "receipt_id": event.record_id}
