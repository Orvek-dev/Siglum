from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner
from pydantic import JsonValue

from siglum.cli_main import app
from siglum.status_runtime import save_soak_evidence
from siglum.trust_loop_runtime import FlightRecorder, SQLiteControlPlaneStore, SQLiteEvidenceLedger

runner = CliRunner()


def test_tui_detail_redacts_payload_and_limits_hard_risk_actions(tmp_path: Path) -> None:
    home = str(tmp_path / "siglum")
    request = _decision_request(
        "terminal.run.external",
        {
            "command": "curl -H 'Authorization: Bearer sk-live-secret' https://example.test",
            "path": "/work/backups",
        },
    )
    asked = json.loads(
        runner.invoke(app, ["decide", "--request-json", json.dumps(request), "--home", home]).stdout
    )

    result = runner.invoke(app, ["tui", "--once", "--home", home])

    assert result.exit_code == 0
    assert "DETAIL" in result.stdout
    assert asked["parked_action_id"][-18:] in result.stdout
    assert "terminal.run.external" in result.stdout
    assert "sk-live-secret" not in result.stdout
    assert "[redacted-secret]" in result.stdout
    assert "legal allow-once(confirm), deny, why, freeze" in result.stdout
    assert "disabled remember, narrow" in result.stdout


def test_tui_detail_names_confirmation_and_resolution_commands(tmp_path: Path) -> None:
    home = str(tmp_path / "siglum")
    request = _decision_request("fs.write", {"path": "/work/tui/a.py"})
    asked = json.loads(
        runner.invoke(app, ["decide", "--request-json", json.dumps(request), "--home", home]).stdout
    )

    result = runner.invoke(app, ["tui", "--once", "--home", home])

    assert result.exit_code == 0
    parked = asked["parked_action_id"]
    assert "confirm required false" in result.stdout
    assert "once siglum approve --parked {0}".format(parked) in result.stdout
    assert "remember siglum approve --parked {0} --remember".format(parked) in result.stdout
    assert "narrow siglum approve --parked {0} --narrow-path <path>".format(parked) in result.stdout
    assert "deny siglum approve --parked {0} --deny".format(parked) in result.stdout


def test_tui_fleet_view_uses_gate_observations_and_live_heartbeats(tmp_path: Path) -> None:
    home = str(tmp_path / "siglum")
    result = runner.invoke(
        app,
        ["hook", "hermes", "--home", home],
        input=json.dumps(
            {
                "session_id": "h.obs",
                "tool": "read_file",
                "args": {"path": "/work/README.md"},
            }
        ),
    )
    assert result.exit_code == 0

    view = runner.invoke(app, ["tui", "--once", "--home", home])

    assert view.exit_code == 0
    assert "FLEET" in view.stdout
    assert "observed" in view.stdout
    assert "hermes" in view.stdout
    assert "run.hermes.hobs" in view.stdout
    assert "fs.read" in view.stdout
    assert "running" in view.stdout.lower()
    assert "normal auto 1" in view.stdout.lower()


def test_tui_action_freeze_blocks_new_decisions(tmp_path: Path) -> None:
    home = str(tmp_path / "siglum")
    result = runner.invoke(app, ["tui", "--action", "freeze", "--home", home])
    decided = json.loads(
        runner.invoke(
            app,
            ["decide", "--request-json", json.dumps(_decision_request("fs.read", {})), "--home", home],
        ).stdout
    )

    assert result.exit_code == 0
    assert json.loads(result.stdout)["active"] is True
    assert decided["decision"] == "deny"
    assert decided["reason"] == "operator_freeze"


def test_tui_action_narrow_resolves_with_path_scope(tmp_path: Path) -> None:
    home = str(tmp_path / "siglum")
    request = _decision_request("fs.write", {"path": "/work/tui/a.py"})
    asked = json.loads(
        runner.invoke(app, ["decide", "--request-json", json.dumps(request), "--home", home]).stdout
    )

    result = runner.invoke(
        app,
        [
            "tui",
            "--action",
            "narrow",
            "--parked",
            asked["parked_action_id"],
            "--narrow-path",
            "/work/tui",
            "--home",
            home,
        ],
    )

    assert result.exit_code == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["grant_scope"] == "narrower"
    assert payload["narrowed_paths"] == ["/work/tui"]


def test_tui_header_reports_unknown_detector_and_soak_without_evidence(tmp_path: Path) -> None:
    home = str(tmp_path / "siglum")

    view = runner.invoke(app, ["tui", "--once", "--home", home])

    assert view.exit_code == 0
    assert "coverage unknown" in view.stdout
    assert "detector unknown" in view.stdout
    assert "soak unknown" in view.stdout


def test_tui_header_reports_bypass_and_soak_evidence(tmp_path: Path) -> None:
    home = tmp_path / "siglum"
    state = _state_for_home(home)
    recorder = FlightRecorder(SQLiteEvidenceLedger(state.ledger_path))
    recorder.record_gate_observation(
        run_id="run.bypass",
        host="hermes",
        surface="independent-detector",
        capability_id="net.fetch",
        governed=False,
    )
    save_soak_evidence(
        SQLiteControlPlaneStore(state.state_path),
        status="running",
        observed_hours=6,
        required_hours=24,
        source="private-eval",
    )

    view = runner.invoke(app, ["tui", "--once", "--home", str(home)])
    status = json.loads(runner.invoke(app, ["status", "--home", str(home)]).stdout)

    assert view.exit_code == 0
    assert "coverage 0% (0/1)" in view.stdout
    assert "detector bypass 1" in view.stdout
    assert "soak 6h/24h running" in view.stdout
    assert status["host_readiness"]["detector"]["status"] == "bypass_detected"
    assert status["host_readiness"]["soak"]["status"] == "running"


def _decision_request(capability_id: str, args: dict[str, str]) -> dict[str, JsonValue]:
    return {
        "principal_id": "agent.hermes",
        "session_id": "h.ask",
        "run_id": "run.hermes.hask",
        "capability_id": capability_id,
        "args": args,
        "context": {"host": "hermes", "surface": "hook"},
    }


def _state_for_home(home: Path):
    from siglum.adapters.claude_code_hook.state import ControlPlaneState

    return ControlPlaneState(home)
