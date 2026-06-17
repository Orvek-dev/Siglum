from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from pydantic import JsonValue

from siglum.credential_broker_runtime import scrub_secret_env
from siglum.daemon_runtime.process_identity import (
    owned_proxy_pid,
    pid_running,
    read_proxy_pid,
    write_proxy_pid,
)

_PROXY_NAME: Final = "proxy"


@dataclass(frozen=True, slots=True)
class DaemonStatus:
    target: str
    status: str
    pid: int | None
    log_path: str
    port: int | None

    def to_payload(self) -> dict[str, JsonValue]:
        return {
            "target": self.target,
            "status": self.status,
            "pid": self.pid,
            "log_path": self.log_path,
            "port": self.port,
        }


@dataclass(frozen=True, slots=True)
class DaemonStartError(RuntimeError):
    status: DaemonStatus
    message: str

    def __str__(self) -> str:
        return self.message


def start_proxy_daemon(
    *,
    home: Path,
    upstream: str,
    bind: str,
    port: int,
    v1_token_required: bool,
    hook_owned_hosts: tuple[str, ...],
) -> DaemonStatus:
    runtime = _runtime_paths(home)
    runtime.dir_path.mkdir(parents=True, exist_ok=True)
    current = status_proxy_daemon(home=home)
    if current.status == "running":
        return current
    config_path = runtime.dir_path / "proxy.config.json"
    ready_path = runtime.dir_path / "proxy.ready.json"
    if ready_path.exists():
        ready_path.unlink()
    config_path.write_text(
        json.dumps(
            {
                "home": str(home),
                "upstream": upstream,
                "bind": bind,
                "port": port,
                "v1_token_required": v1_token_required,
                "hook_owned_hosts": list(hook_owned_hosts),
                "ready_file": str(ready_path),
            },
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    with runtime.log_path.open("ab") as log_file:
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "siglum.daemon_runtime.proxy_process",
                str(config_path),
            ],
            cwd=str(Path.cwd()),
            stdout=log_file,
            stderr=subprocess.STDOUT,
            env=scrub_secret_env(),
            start_new_session=True,
        )
    write_proxy_pid(
        runtime.pid_path,
        pid=process.pid,
        config_path=config_path,
    )
    resolved_port = _wait_for_ready(ready_path)
    if resolved_port is None:
        _cleanup_failed_start(runtime.pid_path, process)
        raise DaemonStartError(
            status=DaemonStatus(
                target=_PROXY_NAME,
                status="failed",
                pid=None,
                log_path=str(runtime.log_path),
                port=None,
            ),
            message="proxy daemon failed to become ready; inspect logs at {0}".format(
                runtime.log_path
            ),
        )
    return DaemonStatus(
        target=_PROXY_NAME,
        status="running",
        pid=process.pid,
        log_path=str(runtime.log_path),
        port=resolved_port,
    )


def status_proxy_daemon(*, home: Path) -> DaemonStatus:
    runtime = _runtime_paths(home)
    pid_file = read_proxy_pid(runtime.pid_path)
    owned_pid = owned_proxy_pid(pid_file)
    status = "running" if owned_pid is not None else "stopped"
    port = _ready_port(runtime.dir_path / "proxy.ready.json")
    return DaemonStatus(
        target=_PROXY_NAME,
        status=status,
        pid=owned_pid,
        log_path=str(runtime.log_path),
        port=port if status == "running" else None,
    )


def stop_proxy_daemon(*, home: Path) -> DaemonStatus:
    runtime = _runtime_paths(home)
    pid = owned_proxy_pid(read_proxy_pid(runtime.pid_path))
    if pid is not None:
        os.kill(pid, signal.SIGTERM)
        _wait_for_stop(pid)
    if runtime.pid_path.exists():
        runtime.pid_path.unlink()
    return status_proxy_daemon(home=home)


def tail_proxy_log(*, home: Path, lines: int = 40) -> dict[str, JsonValue]:
    runtime = _runtime_paths(home)
    if not runtime.log_path.exists():
        return {"target": _PROXY_NAME, "log_path": str(runtime.log_path), "tail": ""}
    content = runtime.log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    return {
        "target": _PROXY_NAME,
        "log_path": str(runtime.log_path),
        "tail": "\n".join(content[-max(lines, 1) :]),
    }


@dataclass(frozen=True, slots=True)
class _RuntimePaths:
    dir_path: Path
    pid_path: Path
    log_path: Path


def _runtime_paths(home: Path) -> _RuntimePaths:
    dir_path = home / "control-plane" / "daemons"
    return _RuntimePaths(
        dir_path=dir_path,
        pid_path=dir_path / "proxy.pid",
        log_path=dir_path / "proxy.log",
    )


def _wait_for_ready(path: Path) -> int | None:
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        port = _ready_port(path)
        if port is not None:
            return port
        time.sleep(0.05)
    return None


def _ready_port(path: Path) -> int | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    port = payload.get("port")
    return port if isinstance(port, int) else None


def _wait_for_stop(pid: int) -> None:
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        if not pid_running(pid):
            return
        time.sleep(0.05)
    os.kill(pid, signal.SIGKILL)


def _cleanup_failed_start(path: Path, process: subprocess.Popen[bytes]) -> None:
    if process.poll() is None:
        process.terminate()
        _wait_for_stop(process.pid)
    if path.exists():
        path.unlink()
