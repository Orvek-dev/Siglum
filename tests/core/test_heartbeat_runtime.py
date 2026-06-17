from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from typer.testing import CliRunner

from siglum.cli_main import app
from siglum.heartbeat_runtime import HostHeartbeat, heartbeat_views, record_heartbeat
from siglum.trust_loop_runtime import SQLiteControlPlaneStore

runner = CliRunner()


def test_heartbeat_cli_makes_tui_show_running_fleet_node(tmp_path: Path) -> None:
    home = tmp_path / "siglum"

    recorded = runner.invoke(
        app,
        [
            "heartbeat",
            "--host",
            "hermes",
            "--session-id",
            "h.live",
            "--run-id",
            "run.hermes.live",
            "--capability-id",
            "fs.write",
            "--surface",
            "pre_tool_call",
            "--status",
            "running",
            "--home",
            str(home),
        ],
    )
    view = runner.invoke(app, ["tui", "--once", "--home", str(home)])

    assert recorded.exit_code == 0
    assert json.loads(recorded.stdout)["status"] == "running"
    assert "live 1" in view.stdout
    assert "hermes" in view.stdout
    assert "run.hermes.live" in view.stdout
    assert "running" in view.stdout
    assert "fs.write" in view.stdout


def test_stale_heartbeat_is_not_reported_as_running(tmp_path: Path) -> None:
    home = tmp_path / "siglum"
    store = SQLiteControlPlaneStore(home / "control-plane" / "state.sqlite")
    old = datetime.now(timezone.utc) - timedelta(minutes=5)
    record_heartbeat(
        store,
        HostHeartbeat(
            host="openclaw",
            session_id="oc.s1",
            run_id="run.openclaw.s1",
            capability_id="terminal.run.external",
            surface="relay",
            status="running",
            last_seen_at=old.isoformat(),
        ),
    )

    rows = heartbeat_views(store, now=datetime.now(timezone.utc), stale_after_seconds=30)

    assert rows[0].display_status == "stale"
