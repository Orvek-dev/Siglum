from __future__ import annotations

import json
from pathlib import Path

from pydantic import JsonValue
from rich.console import Console
from typer.testing import CliRunner

from siglum.adapters.claude_code_hook.state import ControlPlaneState
from siglum.cli_main import app
from siglum.independent_observer_runtime import (
    IndependentObservation,
    record_independent_observation,
)
from siglum.tui_runtime import build_snapshot, render_snapshot
from siglum.trust_loop_runtime import (
    FlightRecorder,
    SQLiteControlPlaneStore,
    SQLiteEvidenceLedger,
)

runner = CliRunner()


def test_tui_incident_banner_prioritizes_freeze_before_fleet(tmp_path: Path) -> None:
    home = tmp_path / "siglum"
    state = ControlPlaneState(home)
    store = SQLiteControlPlaneStore(state.state_path)
    store.kv_set("operator.freeze_reason", "operator_freeze")
    recorder = FlightRecorder(SQLiteEvidenceLedger(state.ledger_path))
    recorder.record_gate_observation(
        run_id="run.bypass",
        host="hermes",
        surface="independent-detector",
        capability_id="net.fetch",
        governed=False,
    )

    snapshot = build_snapshot(state)
    output = _render(snapshot, width=120)

    assert snapshot.incident is not None
    assert snapshot.incident.kind == "frozen"
    assert "FROZEN" in output
    assert "siglum freeze --release" in output
    assert output.index("FROZEN") < output.index("FLEET")


def test_tui_incident_banner_reports_chain_broken(tmp_path: Path) -> None:
    home = tmp_path / "siglum"
    state = ControlPlaneState(home)
    ledger = SQLiteEvidenceLedger(state.ledger_path)
    ledger.append(kind="decision_receipt", run_id="run.chain", payload={"decision": "auto"})
    ledger.force_tamper_for_test(1, {"decision": "deny"})

    snapshot = build_snapshot(state)
    output = _render(snapshot, width=120)

    assert snapshot.incident is not None
    assert snapshot.incident.kind == "chain_broken"
    assert "CHAIN BROKEN" in output
    assert output.index("CHAIN BROKEN") < output.index("FLEET")


def test_tui_ask_detail_shows_five_answers_and_plain_effect(tmp_path: Path) -> None:
    home = tmp_path / "siglum"
    request = _decision_request(
        "fs.write",
        {
            "path": "/work/tui/a.py",
            "content": "token sk-live-secret",
        },
    )
    asked = json.loads(
        runner.invoke(app, ["decide", "--request-json", json.dumps(request), "--home", str(home)]).stdout
    )

    snapshot = build_snapshot(ControlPlaneState(home))
    output = _render(snapshot, width=120)

    assert asked["decision"] == "ask"
    assert "what fs.write" in output
    assert "scope /work/tui/a.py" in output
    assert "undo reversible" in output
    assert "why no_envelope_for_side_effect" in output
    assert "precedent approved 0x" in output
    assert "effect allow this exact request once" in output
    assert "exact_payload_replay_once" not in output
    assert "sk-live-secret" not in output
    assert "[redacted-secret]" in output


def test_tui_health_line_reports_independent_detector_and_weekly_asks(tmp_path: Path) -> None:
    home = tmp_path / "siglum"
    state = ControlPlaneState(home)
    recorder = FlightRecorder(SQLiteEvidenceLedger(state.ledger_path))
    recorder.record_gate_observation(
        run_id="run.obs",
        host="hermes",
        surface="hook",
        capability_id="web.fetch",
        governed=True,
        session_id="h.obs",
        action="fetch",
        target="https://example.com",
    )
    record_independent_observation(
        SQLiteEvidenceLedger(state.ledger_path),
        IndependentObservation(
            event_id="obs-1",
            observed_at="2026-06-17T00:00:00+00:00",
            source="test",
            host="hermes",
            session_id="h.obs",
            run_id="run.obs",
            capability_id="web.fetch",
            action="fetch",
            target="https://example.com",
        ),
    )
    json.loads(
        runner.invoke(
            app,
            [
                "decide",
                "--request-json",
                json.dumps(_decision_request("fs.write", {"path": "/work/tui/a.py"})),
                "--home",
                str(home),
            ],
        ).stdout
    )

    output = _render(build_snapshot(state), width=120)

    assert "independent coverage 100% (1/1)" in output
    assert "observer clear" in output
    assert "asks/wk 1" in output
    assert all(len(line) <= 120 for line in output.splitlines())


def test_tui_observer_label_explains_unknown_breakdown(tmp_path: Path) -> None:
    home = tmp_path / "siglum"
    state = ControlPlaneState(home)
    record_independent_observation(
        SQLiteEvidenceLedger(state.ledger_path),
        IndependentObservation(
            event_id="obs-meta-process",
            observed_at="2026-06-17T00:00:00+00:00",
            source="test",
            host="hermes",
            run_id="run.hermes.meta",
            capability_id="process.observe",
            action="process_alive",
            target="123:hermes",
            process_id=123,
        ),
    )
    record_independent_observation(
        SQLiteEvidenceLedger(state.ledger_path),
        IndependentObservation(
            event_id="obs-meta-socket",
            observed_at="2026-06-17T00:00:01+00:00",
            source="test",
            host="hermes",
            run_id="run.hermes.meta",
            capability_id="process.socket",
            action="socket_fd",
            target="socket:[99]",
            process_id=123,
        ),
    )

    output = _render(build_snapshot(state), width=140)

    assert "observer unknown" in output
    assert "meta_only_observations" in output
    assert "observer detail" in output
    assert "meta process.observe=1 process.socket=1" in output


def test_tui_observer_label_explains_unmatched_join_breakdown(tmp_path: Path) -> None:
    home = tmp_path / "siglum"
    state = ControlPlaneState(home)
    recorder = FlightRecorder(SQLiteEvidenceLedger(state.ledger_path))
    recorder.record_gate_observation(
        run_id="run.obs",
        host="hermes",
        surface="hook",
        capability_id="fs.read",
        governed=True,
        session_id="h.obs",
        action="open",
        target="/work/a.txt",
        observed_at="2026-06-17T00:00:00+00:00",
    )
    record_independent_observation(
        SQLiteEvidenceLedger(state.ledger_path),
        IndependentObservation(
            event_id="obs-target",
            observed_at="2026-06-17T00:00:00+00:00",
            source="test",
            host="hermes",
            session_id="h.obs",
            run_id="run.obs",
            capability_id="fs.read",
            action="open",
            target="/work/b.txt",
        ),
    )

    output = _render(build_snapshot(state), width=140)

    assert "observer bypass 1" in output
    assert "observer detail" in output
    assert "target_mismatch=1" in output


def test_tui_render_is_robust_for_empty_home_at_width_80(tmp_path: Path) -> None:
    snapshot = build_snapshot(ControlPlaneState(tmp_path / "siglum"))
    output = _render(snapshot, width=80)

    assert "SIGLUM CONTROL TOWER" in output
    assert "no pending approvals" in output
    assert "no observations" in output
    assert all(len(line) <= 80 for line in output.splitlines())


def test_tui_fleet_marks_observer_verified_and_unverified_runs(tmp_path: Path) -> None:
    home = tmp_path / "siglum"
    state = ControlPlaneState(home)
    recorder = FlightRecorder(SQLiteEvidenceLedger(state.ledger_path))
    recorder.record_gate_observation(
        run_id="run.verified",
        host="hermes",
        surface="hook",
        capability_id="web.fetch",
        governed=True,
        session_id="h.verified",
        action="fetch",
        target="https://verified.example",
    )
    recorder.record_gate_observation(
        run_id="run.unverified",
        host="hermes",
        surface="hook",
        capability_id="fs.read",
        governed=True,
        session_id="h.unverified",
        action="read",
        target="/work/README.md",
    )
    record_independent_observation(
        SQLiteEvidenceLedger(state.ledger_path),
        IndependentObservation(
            event_id="obs-verified",
            observed_at="2026-06-17T00:00:00+00:00",
            source="test",
            host="hermes",
            session_id="h.verified",
            run_id="run.verified",
            capability_id="web.fetch",
            action="fetch",
            target="https://verified.example",
        ),
    )

    output = _render(build_snapshot(state), width=140)

    assert "observer verified" in output
    assert "observer unverified" in output


def test_tui_ledger_title_is_honest_snapshot_not_live_stream(tmp_path: Path) -> None:
    output = _render(build_snapshot(ControlPlaneState(tmp_path / "siglum")), width=120)

    assert "LEDGER snapshot" in output
    assert "r refresh" in output
    assert "LEDGER live" not in output


def test_tui_north_star_shows_top_weekly_ask_source(tmp_path: Path) -> None:
    home = tmp_path / "siglum"
    request_one = _decision_request("fs.write", {"path": "/work/tui/a.py"})
    request_two = dict(request_one)
    request_two["run_id"] = "run.hermes.tui.2"
    request_two["args"] = {"path": "/work/tui/b.py"}
    for request in (request_one, request_two):
        json.loads(
            runner.invoke(
                app,
                ["decide", "--request-json", json.dumps(request), "--home", str(home)],
            ).stdout
        )

    output = _render(build_snapshot(ControlPlaneState(home)), width=120)

    assert "top ask fs.write 2/wk" in output


def test_tui_prompt_key_a_allows_once_not_remember(tmp_path: Path) -> None:
    home = str(tmp_path / "siglum")
    asked = _park_fs_write(home)

    result = runner.invoke(app, ["tui", "--home", home], input="a\n{0}\nq\n".format(asked))

    assert result.exit_code == 0, result.stdout
    assert '"replay": "approved_for_exact_payload_once"' in result.stdout
    assert '"remembered": true' not in result.stdout


def test_tui_prompt_key_m_remembers_session_grant(tmp_path: Path) -> None:
    home = str(tmp_path / "siglum")
    asked = _park_fs_write(home)

    result = runner.invoke(app, ["tui", "--home", home], input="m\n{0}\nq\n".format(asked))

    assert result.exit_code == 0, result.stdout
    assert '"remembered": true' in result.stdout


def _decision_request(capability_id: str, args: dict[str, JsonValue]) -> dict[str, JsonValue]:
    return {
        "principal_id": "agent.hermes",
        "session_id": "h.tui",
        "run_id": "run.hermes.tui",
        "capability_id": capability_id,
        "args": args,
        "context": {"host": "hermes", "surface": "hook"},
    }


def _park_fs_write(home: str) -> str:
    response = json.loads(
        runner.invoke(
            app,
            [
                "decide",
                "--request-json",
                json.dumps(_decision_request("fs.write", {"path": "/work/tui/a.py"})),
                "--home",
                home,
            ],
        ).stdout
    )
    return str(response["parked_action_id"])


def _render(snapshot, *, width: int) -> str:
    console = Console(color_system=None, force_terminal=False, record=True, width=width)
    render_snapshot(snapshot, console)
    return console.export_text()
