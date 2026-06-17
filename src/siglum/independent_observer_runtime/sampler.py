from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from siglum.credential_broker_runtime.env import scrub_secret_env
from siglum.independent_observer_runtime.runtime import (
    IndependentObservation,
    stable_observation_hash,
)
from siglum.independent_observer_runtime.process_tree import process_tree_pids
from siglum.independent_observer_runtime.sampler_types import CommandResult

CommandRunner = Callable[[tuple[str, ...]], CommandResult]


@dataclass(frozen=True, slots=True)
class ObservedProcessContext:
    pid: int
    host: str
    run_id: str
    session_id: str | None
    observed_at: str
    source: str = "siglum-independent-observer"


def collect_process_observations(
    context: ObservedProcessContext,
    *,
    run_command: CommandRunner | None = None,
) -> tuple[IndependentObservation, ...]:
    if run_command is None and not _pid_exists(context.pid):
        return ()
    runner = _run_command if run_command is None else run_command
    observations = [
        _process_observation(context, _process_name(context.pid, run_command=runner))
    ]
    lsof = runner(("lsof", "-nP", "-p", str(context.pid)))
    if lsof.code == 0 and lsof.stdout.strip():
        observations.extend(_observations_from_lsof(context, lsof.stdout))
    else:
        observations.extend(_observations_from_proc(context))
    return tuple(_dedupe(observations))


def collect_process_tree_observations(
    context: ObservedProcessContext,
    *,
    run_command: CommandRunner | None = None,
) -> tuple[IndependentObservation, ...]:
    runner = _run_command if run_command is None else run_command
    child_runner = None if run_command is None else runner
    observations: list[IndependentObservation] = []
    for pid in _process_tree_pids(context.pid, run_command=runner):
        observations.extend(
            collect_process_observations(
                ObservedProcessContext(
                    pid=pid,
                    host=context.host,
                    run_id=context.run_id,
                    session_id=context.session_id,
                    observed_at=context.observed_at,
                    source=context.source,
                ),
                run_command=child_runner,
            )
        )
    return tuple(_dedupe(observations))


def observations_to_jsonl(observations: tuple[IndependentObservation, ...]) -> str:
    return "".join(
        json.dumps(item.model_dump(mode="json"), sort_keys=True) + "\n"
        for item in observations
    )


def _run_command(command: tuple[str, ...]) -> CommandResult:
    try:
        completed = subprocess.run(
            list(command),
            text=True,
            capture_output=True,
            timeout=5,
            env=scrub_secret_env(),
            check=False,
        )
    except FileNotFoundError as exc:
        return CommandResult(code=127, stdout="", stderr=str(exc))
    return CommandResult(
        code=completed.returncode,
        stdout=completed.stdout,
        stderr=completed.stderr,
    )


def _process_name(pid: int, *, run_command: CommandRunner) -> str:
    ps = run_command(("ps", "-p", str(pid), "-o", "comm="))
    name = ps.stdout.strip().splitlines()
    return name[0].strip() if ps.code == 0 and name else "pid:{0}".format(pid)


def _pid_exists(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return not _pid_is_zombie(pid)


def _pid_is_zombie(pid: int, *, proc_dir: Path = Path("/proc")) -> bool:
    stat_path = proc_dir / str(pid) / "stat"
    try:
        stat = stat_path.read_text(errors="replace")
    except FileNotFoundError:
        return False
    parts = stat.rsplit(")", 1)
    if len(parts) != 2:
        return False
    fields = parts[1].split()
    return bool(fields) and fields[0] == "Z"


def _process_tree_pids(pid: int, *, run_command: CommandRunner) -> tuple[int, ...]:
    ps = run_command(("ps", "-eo", "pid=,ppid="))
    return process_tree_pids(pid, ps)


def _process_observation(context: ObservedProcessContext, name: str) -> IndependentObservation:
    return _observation(
        context,
        capability_id="process.observe",
        action="process_alive",
        target="{0}:{1}".format(context.pid, name),
        suffix="process",
    )


def _observations_from_lsof(
    context: ObservedProcessContext, output: str
) -> tuple[IndependentObservation, ...]:
    rows: list[IndependentObservation] = []
    for index, line in enumerate(output.splitlines()):
        if index == 0 or not line.strip():
            continue
        parsed = _parse_lsof_line(line)
        if parsed is None:
            continue
        capability_id, action, target = parsed
        rows.append(
            _observation(
                context,
                capability_id=capability_id,
                action=action,
                target=target,
                suffix=str(index),
            )
        )
    return tuple(rows)


def _parse_lsof_line(line: str) -> tuple[str, str, str] | None:
    columns = line.split()
    if len(columns) < 5:
        return None
    fd = columns[3]
    fd_type = columns[4]
    if fd_type in {"IPv4", "IPv6"}:
        name = _socket_name(columns)
        return ("net.connect", "socket", _network_target(name))
    if len(columns) < 9:
        return None
    name = " ".join(columns[8:])
    if fd_type not in {"REG", "DIR", "LINK"}:
        return None
    capability = "fs.write" if "w" in fd.lower() or "u" in fd.lower() else "fs.read"
    action = "write" if capability == "fs.write" else "open"
    return (capability, action, name)


def _socket_name(columns: list[str]) -> str:
    for marker in ("TCP", "UDP"):
        if marker in columns:
            index = columns.index(marker)
            return " ".join(columns[index + 1 :])
    return " ".join(columns[8:]) if len(columns) >= 9 else " ".join(columns[5:])


def _network_target(name: str) -> str:
    if "->" not in name:
        return name.split()[0]
    right = name.split("->", 1)[1].split()[0]
    return right.strip()


def _observations_from_proc(context: ObservedProcessContext) -> tuple[IndependentObservation, ...]:
    fd_dir = Path("/proc") / str(context.pid) / "fd"
    if not fd_dir.exists():
        return ()
    rows: list[IndependentObservation] = []
    try:
        entries = sorted(fd_dir.iterdir(), key=lambda item: item.name)
    except OSError:
        return ()
    for index, entry in enumerate(entries):
        try:
            target = os.readlink(entry)
        except OSError:
            continue
        if target.startswith("socket:"):
            rows.append(
                _observation(
                    context,
                    capability_id="process.socket",
                    action="socket_fd",
                    target=target,
                    suffix=entry.name,
                )
            )
        elif target.startswith("/"):
            rows.append(_observation(context, capability_id="fs.read", action="open", target=target, suffix=str(index)))
    return tuple(rows)


def _observation(
    context: ObservedProcessContext,
    *,
    capability_id: str,
    action: str,
    target: str,
    suffix: str,
) -> IndependentObservation:
    return IndependentObservation(
        event_id="{0}:{1}:{2}:{3}".format(context.run_id, context.pid, capability_id, suffix),
        observed_at=context.observed_at,
        source=context.source,
        host=context.host,
        session_id=context.session_id,
        run_id=context.run_id,
        capability_id=capability_id,
        action=action,
        target=target,
        process_id=context.pid,
        action_hash=stable_observation_hash(action),
        target_hash=stable_observation_hash(target),
    )


def _dedupe(observations: list[IndependentObservation]) -> tuple[IndependentObservation, ...]:
    seen: set[tuple[str, str, str]] = set()
    rows: list[IndependentObservation] = []
    for observation in observations:
        key = (observation.capability_id, observation.action_hash or "", observation.target_hash or "")
        if key in seen:
            continue
        seen.add(key)
        rows.append(observation)
    return tuple(rows)
