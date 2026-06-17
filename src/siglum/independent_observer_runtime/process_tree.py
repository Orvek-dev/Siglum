from __future__ import annotations

from pathlib import Path

from .sampler_types import CommandResult


def process_tree_pids(pid: int, ps: CommandResult) -> tuple[int, ...]:
    if ps.code == 0:
        return _process_tree_pids_from_ps(pid, ps.stdout)
    return _process_tree_pids_from_proc(pid)


def _process_tree_pids_from_ps(pid: int, stdout: str) -> tuple[int, ...]:
    children: dict[int, list[int]] = {}
    for line in stdout.splitlines():
        parts = line.split()
        if len(parts) != 2:
            continue
        try:
            child_pid = int(parts[0])
            parent_pid = int(parts[1])
        except ValueError:
            continue
        children.setdefault(parent_pid, []).append(child_pid)
    return _walk_tree(pid, children)


def _process_tree_pids_from_proc(pid: int) -> tuple[int, ...]:
    proc_dir = Path("/proc")
    if not proc_dir.exists():
        return (pid,)
    children: dict[int, list[int]] = {}
    for entry in proc_dir.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            stat = (entry / "stat").read_text(errors="replace")
        except OSError:
            continue
        parts = stat.rsplit(")", 1)
        if len(parts) != 2:
            continue
        fields = parts[1].split()
        if len(fields) < 2:
            continue
        try:
            child_pid = int(entry.name)
            parent_pid = int(fields[1])
        except ValueError:
            continue
        children.setdefault(parent_pid, []).append(child_pid)
    return _walk_tree(pid, children)


def _walk_tree(pid: int, children: dict[int, list[int]]) -> tuple[int, ...]:
    rows: list[int] = []
    pending = [pid]
    while pending:
        current = pending.pop(0)
        rows.append(current)
        pending.extend(sorted(children.get(current, ())))
    return tuple(dict.fromkeys(rows))
