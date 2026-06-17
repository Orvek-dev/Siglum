from __future__ import annotations

import json

import siglum.independent_observer_runtime.sampler as sampler
from siglum.independent_observer_runtime import IndependentObservation
from siglum.independent_observer_runtime.sampler import (
    CommandResult,
    ObservedProcessContext,
    collect_process_observations,
    collect_process_tree_observations,
    observations_to_jsonl,
)


def test_process_tree_sampler_drops_exited_root_with_default_runner(monkeypatch) -> None:
    monkeypatch.setattr(sampler, "_process_tree_pids", lambda pid, *, run_command: (pid,))
    monkeypatch.setattr(sampler, "_pid_exists", lambda pid: False)

    observations = collect_process_tree_observations(
        ObservedProcessContext(
            pid=100,
            host="hermes",
            run_id="run.hermes.exited",
            session_id="sess.exited",
            observed_at="2026-06-14T00:00:00+00:00",
            source="unit-sensor",
        )
    )

    assert observations == ()


def test_active_sampler_collects_network_file_and_process_observations() -> None:
    def fake_runner(command: tuple[str, ...]) -> CommandResult:
        if command[:2] == ("lsof", "-nP"):
            return CommandResult(
                code=0,
                stdout="\n".join(
                    (
                        "COMMAND PID USER FD TYPE DEVICE SIZE/OFF NODE NAME",
                        "python 123 siglum cwd DIR 1,2 64 10 /work",
                        "python 123 siglum txt REG 1,2 1 11 /usr/bin/python3",
                        "python 123 siglum 3u IPv4 0t0 TCP 10.0.0.2:51111->api.openai.com:443 (ESTABLISHED)",
                        "python 123 siglum 4r REG 1,2 20 12 /work/README.md",
                        "python 123 siglum 5w REG 1,2 20 13 /work/out.txt",
                    )
                ),
                stderr="",
            )
        if command[:3] == ("ps", "-p", "123"):
            return CommandResult(code=0, stdout="python3\n", stderr="")
        return CommandResult(code=1, stdout="", stderr="unexpected")

    observations = collect_process_observations(
        ObservedProcessContext(
            pid=123,
            host="hermes",
            run_id="run.hermes.sensor",
            session_id="sess.sensor",
            observed_at="2026-06-14T00:00:00+00:00",
            source="unit-sensor",
        ),
        run_command=fake_runner,
    )
    reparsed = [
        IndependentObservation.model_validate(json.loads(line))
        for line in observations_to_jsonl(observations).splitlines()
    ]

    assert {item.capability_id for item in reparsed} >= {
        "net.connect",
        "fs.read",
        "fs.write",
        "process.observe",
    }
    assert any(item.target == "api.openai.com:443" for item in reparsed)
    assert any(item.target == "/work/README.md" for item in reparsed)
    assert all(item.process_id == 123 for item in reparsed)
    assert all(item.action_hash for item in reparsed)
    assert all(item.target_hash for item in reparsed)


def test_active_sampler_collects_process_tree_children() -> None:
    def fake_runner(command: tuple[str, ...]) -> CommandResult:
        if command == ("ps", "-eo", "pid=,ppid="):
            return CommandResult(code=0, stdout="100 1\n101 100\n102 101\n200 1\n", stderr="")
        if command[:2] == ("lsof", "-nP"):
            pid = command[-1]
            return CommandResult(
                code=0,
                stdout="\n".join(
                    (
                        "COMMAND PID USER FD TYPE DEVICE SIZE/OFF NODE NAME",
                        f"python {pid} siglum 3w REG 1,2 20 12 /tmp/tree-{pid}.txt",
                    )
                ),
                stderr="",
            )
        if command[:2] == ("ps", "-p"):
            return CommandResult(code=0, stdout="python3\n", stderr="")
        return CommandResult(code=1, stdout="", stderr="unexpected")

    observations = collect_process_tree_observations(
        ObservedProcessContext(
            pid=100,
            host="hermes",
            run_id="run.hermes.tree",
            session_id="sess.tree",
            observed_at="2026-06-14T00:00:00+00:00",
            source="unit-sensor",
        ),
        run_command=fake_runner,
    )

    observed_pids = {item.process_id for item in observations}
    assert observed_pids == {100, 101, 102}
    assert any(item.target == "/tmp/tree-102.txt" for item in observations)


def test_active_sampler_falls_back_to_root_pid_when_tree_command_is_missing() -> None:
    def fake_runner(command: tuple[str, ...]) -> CommandResult:
        if command == ("ps", "-eo", "pid=,ppid="):
            return CommandResult(code=127, stdout="", stderr="ps missing")
        if command[:2] == ("lsof", "-nP"):
            return CommandResult(
                code=0,
                stdout="\n".join(
                    (
                        "COMMAND PID USER FD TYPE DEVICE SIZE/OFF NODE NAME",
                        "python 100 siglum 3w REG 1,2 20 12 /tmp/root.txt",
                    )
                ),
                stderr="",
            )
        if command[:2] == ("ps", "-p"):
            return CommandResult(code=127, stdout="", stderr="ps missing")
        return CommandResult(code=1, stdout="", stderr="unexpected")

    observations = collect_process_tree_observations(
        ObservedProcessContext(
            pid=100,
            host="hermes",
            run_id="run.hermes.tree",
            session_id="sess.tree",
            observed_at="2026-06-14T00:00:00+00:00",
            source="unit-sensor",
        ),
        run_command=fake_runner,
    )

    assert {item.process_id for item in observations} == {100}
    assert any(item.target == "/tmp/root.txt" for item in observations)
