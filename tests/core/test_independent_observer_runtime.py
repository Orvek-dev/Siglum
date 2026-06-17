from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from siglum.cli_main import app
from siglum.independent_observer_runtime import (
    IndependentObservation,
    compare_independent_observations,
    record_independent_observation,
)
from siglum.independent_observer_runtime.sampler import _pid_is_zombie
from siglum.trust_loop_runtime import (
    FlightRecorder,
    SQLiteEvidenceLedger,
)

runner = CliRunner()


def test_sampler_treats_proc_zombie_as_exited(tmp_path: Path) -> None:
    zombie_proc = tmp_path / "123"
    zombie_proc.mkdir()
    zombie_proc.joinpath("stat").write_text("123 (bash) Z 1 1 1 0 0\n", encoding="utf-8")
    running_proc = tmp_path / "124"
    running_proc.mkdir()
    running_proc.joinpath("stat").write_text("124 (bash) S 1 1 1 0 0\n", encoding="utf-8")

    assert _pid_is_zombie(123, proc_dir=tmp_path) is True
    assert _pid_is_zombie(124, proc_dir=tmp_path) is False


def test_independent_report_detects_action_missing_from_gate_observations(
    tmp_path: Path,
) -> None:
    ledger = SQLiteEvidenceLedger(tmp_path / "ledger.sqlite3")
    recorder = FlightRecorder(ledger)
    recorder.record_gate_observation(
        run_id="run.hermes.1",
        host="hermes",
        surface="hook",
        capability_id="fs.read",
        governed=True,
        decision_receipt_record_id="trust.ev.000001",
    )
    record_independent_observation(
        ledger,
        IndependentObservation(
            event_id="obs-1",
            observed_at="2026-06-14T01:00:00+00:00",
            source="fs_usage",
            host="hermes",
            session_id="h.1",
            run_id="run.hermes.1",
            capability_id="fs.read",
            action="open",
            target="/work/README.md",
        ),
    )
    record_independent_observation(
        ledger,
        IndependentObservation(
            event_id="obs-2",
            observed_at="2026-06-14T01:00:01+00:00",
            source="fs_usage",
            host="hermes",
            session_id="h.1",
            run_id="run.hermes.2",
            capability_id="fs.write",
            action="write",
            target="/work/out.txt",
        ),
    )

    report = compare_independent_observations(tuple(ledger.records()))

    assert report.observed == 2
    assert report.governed == 1
    assert report.bypass_count == 1
    assert report.status == "bypass_detected"
    assert report.bypasses[0].event_id == "obs-2"


def test_independent_report_ignores_process_observe_as_join_metadata(
    tmp_path: Path,
) -> None:
    ledger = SQLiteEvidenceLedger(tmp_path / "ledger.sqlite3")
    record_independent_observation(
        ledger,
        IndependentObservation(
            event_id="obs-process",
            observed_at="2026-06-14T01:00:00+00:00",
            source="ps",
            host="hermes",
            run_id="run.hermes.process",
            capability_id="process.observe",
            action="process_alive",
            target="123:hermes",
            process_id=123,
        ),
    )

    report = compare_independent_observations(tuple(ledger.records()))

    assert report.observed == 0
    assert report.meta_observed == 1
    assert report.total_observed == 1
    assert report.governed == 0
    assert report.bypass_count == 0
    assert report.status == "unknown"
    assert report.unknown_reason == "meta_only_observations"


def test_independent_report_ignores_unresolved_process_socket_metadata(
    tmp_path: Path,
) -> None:
    ledger = SQLiteEvidenceLedger(tmp_path / "ledger.sqlite3")
    record_independent_observation(
        ledger,
        IndependentObservation(
            event_id="obs-socket-fd",
            observed_at="2026-06-14T01:00:00+00:00",
            source="proc-fd",
            host="hermes",
            run_id="run.hermes.process",
            capability_id="process.socket",
            action="socket_fd",
            target="socket:[4753550]",
            process_id=123,
        ),
    )

    report = compare_independent_observations(tuple(ledger.records()))

    assert report.observed == 0
    assert report.meta_observed == 1
    assert report.total_observed == 1
    assert report.governed == 0
    assert report.bypass_count == 0
    assert report.status == "unknown"
    assert report.unknown_reason == "meta_only_observations"


def test_independent_report_matches_network_socket_to_external_terminal_gate(
    tmp_path: Path,
) -> None:
    ledger = SQLiteEvidenceLedger(tmp_path / "ledger.sqlite3")
    recorder = FlightRecorder(ledger)
    recorder.record_gate_observation(
        run_id="run.hermes.net",
        host="hermes",
        surface="hook",
        capability_id="terminal.run.external",
        governed=True,
        decision_receipt_record_id="trust.ev.000001",
    )
    record_independent_observation(
        ledger,
        IndependentObservation(
            event_id="obs-net",
            observed_at="2026-06-14T01:00:00+00:00",
            source="lsof",
            host="hermes",
            run_id="run.hermes.net",
            capability_id="net.connect",
            action="socket",
            target="example.com:443",
            process_id=456,
        ),
    )

    report = compare_independent_observations(tuple(ledger.records()))

    assert report.observed == 1
    assert report.governed == 1
    assert report.bypass_count == 0
    assert report.status == "clear"


def test_observe_cli_imports_jsonl_and_status_splits_independent_detector(
    tmp_path: Path,
) -> None:
    home = tmp_path / "siglum"
    event = {
        "event_id": "obs-cli-1",
        "observed_at": "2026-06-14T01:00:00+00:00",
        "source": "observer",
        "host": "hermes",
        "session_id": "h.cli",
        "run_id": "run.hermes.unseen",
        "capability_id": "terminal.run.external",
        "action": "exec",
        "target": "curl https://example.test",
    }
    path = tmp_path / "observe.jsonl"
    path.write_text(json.dumps(event) + "\n", encoding="utf-8")

    imported = runner.invoke(
        app,
        ["observe", "--import-jsonl", str(path), "--home", str(home)],
    )
    status = runner.invoke(app, ["status", "--home", str(home)])

    assert imported.exit_code == 0, imported.stdout
    assert json.loads(imported.stdout)["imported"] == 1
    payload = json.loads(status.stdout)
    readiness = payload["host_readiness"]
    assert readiness["self_reported_detector"]["status"] == "unknown"
    assert readiness["independent_detector"]["status"] == "bypass_detected"
    assert readiness["independent_detector"]["bypass_count"] == 1
    assert readiness["independent_coverage_label"] == "independent coverage 0% (0/1)"


def test_independent_report_uses_target_hash_and_time_window_for_matching(
    tmp_path: Path,
) -> None:
    ledger = SQLiteEvidenceLedger(tmp_path / "ledger.sqlite3")
    recorder = FlightRecorder(ledger)
    recorder.record_gate_observation(
        run_id="run.hermes.precise",
        host="hermes",
        surface="hook",
        capability_id="fs.read",
        governed=True,
        decision_receipt_record_id="trust.ev.000001",
        session_id="sess.precise",
        action="open",
        target="/work/a.txt",
        observed_at="2026-06-14T00:00:00+00:00",
    )
    matching = IndependentObservation(
        event_id="obs-match",
        observed_at="2026-06-14T00:00:02+00:00",
        source="unit-sensor",
        host="hermes",
        session_id="sess.precise",
        run_id="run.hermes.precise",
        capability_id="fs.read",
        action="open",
        target="/work/a.txt",
        process_id=123,
    )
    mismatched_target = IndependentObservation(
        event_id="obs-bypass",
        observed_at="2026-06-14T00:00:03+00:00",
        source="unit-sensor",
        host="hermes",
        session_id="sess.precise",
        run_id="run.hermes.precise",
        capability_id="fs.read",
        action="open",
        target="/work/b.txt",
        process_id=123,
    )
    stale_window = IndependentObservation(
        event_id="obs-stale",
        observed_at="2026-06-14T00:00:30+00:00",
        source="unit-sensor",
        host="hermes",
        session_id="sess.precise",
        run_id="run.hermes.precise",
        capability_id="fs.read",
        action="open",
        target="/work/a.txt",
        process_id=123,
    )
    record_independent_observation(ledger, matching)
    record_independent_observation(ledger, mismatched_target)
    record_independent_observation(ledger, stale_window)

    report = compare_independent_observations(tuple(ledger.records()))

    assert report.observed == 3
    assert report.governed == 1
    assert [item.event_id for item in report.bypasses] == ["obs-bypass", "obs-stale"]
    assert report.unmatched_count == 2
    assert report.join_reason_counts["matched"] == 1
    assert report.join_reason_counts["target_mismatch"] == 1
    assert report.join_reason_counts["time_window_mismatch"] == 1


def test_independent_report_splits_unknown_join_causes(tmp_path: Path) -> None:
    ledger = SQLiteEvidenceLedger(tmp_path / "ledger.sqlite3")
    recorder = FlightRecorder(ledger)
    recorder.record_gate_observation(
        run_id="run.hermes.join",
        host="hermes",
        surface="hook",
        capability_id="fs.read",
        governed=True,
        decision_receipt_record_id="trust.ev.000001",
        session_id="sess.join",
        process_id=100,
        action="open",
        target="/work/a.txt",
        observed_at="2026-06-14T00:00:00+00:00",
    )
    observations = (
        IndependentObservation(
            event_id="obs-cap",
            observed_at="2026-06-14T00:00:01+00:00",
            source="unit-sensor",
            host="hermes",
            session_id="sess.join",
            run_id="run.hermes.join",
            capability_id="fs.write",
            action="open",
            target="/work/a.txt",
            process_id=100,
        ),
        IndependentObservation(
            event_id="obs-session",
            observed_at="2026-06-14T00:00:01+00:00",
            source="unit-sensor",
            host="hermes",
            session_id="sess.other",
            run_id="run.hermes.join",
            capability_id="fs.read",
            action="open",
            target="/work/a.txt",
            process_id=100,
        ),
        IndependentObservation(
            event_id="obs-process",
            observed_at="2026-06-14T00:00:01+00:00",
            source="unit-sensor",
            host="hermes",
            session_id="sess.join",
            run_id="run.hermes.join",
            capability_id="fs.read",
            action="open",
            target="/work/a.txt",
            process_id=101,
        ),
        IndependentObservation(
            event_id="obs-action",
            observed_at="2026-06-14T00:00:01+00:00",
            source="unit-sensor",
            host="hermes",
            session_id="sess.join",
            run_id="run.hermes.join",
            capability_id="fs.read",
            action="stat",
            target="/work/a.txt",
            process_id=100,
        ),
        IndependentObservation(
            event_id="obs-run",
            observed_at="2026-06-14T00:00:01+00:00",
            source="unit-sensor",
            host="hermes",
            session_id="sess.join",
            run_id="run.hermes.missing",
            capability_id="fs.read",
            action="open",
            target="/work/a.txt",
            process_id=100,
        ),
    )
    for observation in observations:
        record_independent_observation(ledger, observation)

    report = compare_independent_observations(tuple(ledger.records()))

    assert report.unmatched_count == 5
    assert report.join_reason_counts["capability_mismatch"] == 1
    assert report.join_reason_counts["session_mismatch"] == 1
    assert report.join_reason_counts["process_mismatch"] == 1
    assert report.join_reason_counts["action_mismatch"] == 1
    assert report.join_reason_counts["no_governed_candidate"] == 1


def test_independent_report_splits_meta_observation_sources(tmp_path: Path) -> None:
    ledger = SQLiteEvidenceLedger(tmp_path / "ledger.sqlite3")
    record_independent_observation(
        ledger,
        IndependentObservation(
            event_id="obs-process",
            observed_at="2026-06-14T01:00:00+00:00",
            source="ps",
            host="hermes",
            run_id="run.hermes.process",
            capability_id="process.observe",
            action="process_alive",
            target="123:hermes",
            process_id=123,
        ),
    )
    record_independent_observation(
        ledger,
        IndependentObservation(
            event_id="obs-socket",
            observed_at="2026-06-14T01:00:00+00:00",
            source="proc-fd",
            host="hermes",
            run_id="run.hermes.process",
            capability_id="process.socket",
            action="socket_fd",
            target="socket:[4753550]",
            process_id=123,
        ),
    )

    report = compare_independent_observations(tuple(ledger.records()))

    assert report.meta_reason_counts == {"process.observe": 1, "process.socket": 1}
