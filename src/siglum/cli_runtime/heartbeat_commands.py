from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from pathlib import Path

import typer

from .context import echo_json, state_for_home


class HeartbeatStatusOption(str, Enum):
    running = "running"
    blocked = "blocked"
    idle = "idle"


def register_heartbeat_commands(app: typer.Typer) -> None:
    @app.command("heartbeat", help="Record a live host/session/tool heartbeat for the fleet view.")
    def heartbeat(
        host: str = typer.Option(..., "--host"),
        session_id: str = typer.Option(..., "--session-id"),
        run_id: str = typer.Option(..., "--run-id"),
        capability_id: str = typer.Option(..., "--capability-id"),
        surface: str = typer.Option("host", "--surface"),
        status: HeartbeatStatusOption = typer.Option(HeartbeatStatusOption.running, "--status"),
        home: Path | None = typer.Option(None, "--home"),
    ) -> None:
        from siglum.heartbeat_runtime import HostHeartbeat, record_heartbeat
        from siglum.trust_loop_runtime import SQLiteControlPlaneStore

        state = state_for_home(home)
        heartbeat_record = record_heartbeat(
            SQLiteControlPlaneStore(state.state_path),
            HostHeartbeat(
                host=host,
                session_id=session_id,
                run_id=run_id,
                capability_id=capability_id,
                surface=surface,
                status=status.value,
                last_seen_at=datetime.now(timezone.utc).isoformat(),
            ),
        )
        echo_json(heartbeat_record.model_dump(mode="json"))
