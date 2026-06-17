from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from siglum.credential_broker_runtime import scrub_secret_env

_PROXY_NAME: Final = "proxy"
_PROXY_PROCESS_MARKER: Final = "siglum.daemon_runtime.proxy_process"


@dataclass(frozen=True, slots=True)
class PidFile:
    pid: int
    config_path: str | None


def write_proxy_pid(path: Path, *, pid: int, config_path: Path) -> None:
    path.write_text(
        json.dumps(
            {
                "pid": pid,
                "target": _PROXY_NAME,
                "marker": _PROXY_PROCESS_MARKER,
                "config_path": str(config_path),
            },
            sort_keys=True,
        ),
        encoding="utf-8",
    )


def read_proxy_pid(path: Path) -> PidFile | None:
    try:
        raw = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    try:
        payload = json.loads(raw)
    except ValueError:
        try:
            return PidFile(pid=int(raw), config_path=None)
        except ValueError:
            return None
    if not isinstance(payload, dict):
        return None
    pid = payload.get("pid")
    config_path = payload.get("config_path")
    if not isinstance(pid, int):
        return None
    return PidFile(
        pid=pid,
        config_path=str(config_path) if isinstance(config_path, str) else None,
    )


def pid_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def owned_proxy_pid(pid_file: PidFile | None) -> int | None:
    if pid_file is None or not pid_running(pid_file.pid):
        return None
    command = _process_command(pid_file.pid)
    if _PROXY_PROCESS_MARKER not in command:
        return None
    if pid_file.config_path is not None and pid_file.config_path not in command:
        return None
    return pid_file.pid


def _process_command(pid: int) -> str:
    try:
        result = subprocess.run(
            ["ps", "-p", str(pid), "-o", "command="],
            check=False,
            capture_output=True,
            text=True,
            timeout=1.0,
            env=scrub_secret_env(),
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""
