from __future__ import annotations

import json
import socket
import subprocess
import sys
from pathlib import Path

from typer.testing import CliRunner

from siglum.cli_main import app

runner = CliRunner()


def test_daemon_lifecycle_start_status_logs_stop(tmp_path: Path) -> None:
    home = str(tmp_path / "siglum")

    started = runner.invoke(
        app,
        [
            "daemon",
            "start",
            "proxy",
            "--upstream",
            "http://127.0.0.1:1",
            "--port",
            "0",
            "--home",
            home,
        ],
    )
    assert started.exit_code == 0, started.output
    start_payload = json.loads(started.stdout)
    assert start_payload["target"] == "proxy"
    assert start_payload["status"] == "running"
    assert Path(start_payload["log_path"]).exists()

    status = runner.invoke(app, ["daemon", "status", "proxy", "--home", home])
    assert status.exit_code == 0, status.output
    status_payload = json.loads(status.stdout)
    assert status_payload["status"] == "running"
    assert status_payload["pid"] == start_payload["pid"]

    logs = runner.invoke(app, ["daemon", "logs", "proxy", "--home", home])
    assert logs.exit_code == 0, logs.output
    log_payload = json.loads(logs.stdout)
    assert log_payload["log_path"] == start_payload["log_path"]
    assert "llm proxy" in log_payload["tail"].lower()

    stopped = runner.invoke(app, ["daemon", "stop", "proxy", "--home", home])
    assert stopped.exit_code == 0, stopped.output
    assert json.loads(stopped.stdout)["status"] == "stopped"

    after = runner.invoke(app, ["daemon", "status", "proxy", "--home", home])
    assert json.loads(after.stdout)["status"] == "stopped"


def test_daemon_lifecycle_uses_single_control_plane_root(tmp_path: Path) -> None:
    home = str(tmp_path / "siglum")

    started = runner.invoke(
        app,
        [
            "daemon",
            "start",
            "proxy",
            "--upstream",
            "http://127.0.0.1:1",
            "--port",
            "0",
            "--home",
            home,
        ],
    )
    try:
        payload = json.loads(started.stdout)
        assert "/control-plane/daemons/" in payload["log_path"]
        assert "/control-plane/control-plane/" not in payload["log_path"]
    finally:
        runner.invoke(app, ["daemon", "stop", "proxy", "--home", home])


def test_daemon_start_fails_when_proxy_port_is_unavailable(tmp_path: Path) -> None:
    home = str(tmp_path / "siglum")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        port = sock.getsockname()[1]

        started = runner.invoke(
            app,
            [
                "daemon",
                "start",
                "proxy",
                "--upstream",
                "http://127.0.0.1:1",
                "--port",
                str(port),
                "--home",
                home,
            ],
        )

    assert started.exit_code == 1
    payload = json.loads(started.stdout)
    assert payload["status"] == "failed"
    assert payload["target"] == "proxy"
    assert payload["port"] is None

    status = runner.invoke(app, ["daemon", "status", "proxy", "--home", home])
    assert status.exit_code == 0, status.output
    assert json.loads(status.stdout)["status"] == "stopped"


def test_daemon_refuses_nonloopback_bind_without_v1_auth(tmp_path: Path) -> None:
    home = str(tmp_path / "siglum")

    started = runner.invoke(
        app,
        [
            "daemon",
            "start",
            "proxy",
            "--bind",
            "0.0.0.0",
            "--upstream",
            "http://127.0.0.1:1",
            "--port",
            "0",
            "--home",
            home,
        ],
    )

    assert started.exit_code != 0
    assert "--require-v1-auth" in started.output

    status = runner.invoke(app, ["daemon", "status", "proxy", "--home", home])
    assert status.exit_code == 0, status.output
    assert json.loads(status.stdout)["status"] == "stopped"


def test_daemon_nonloopback_bind_can_require_v1_auth(tmp_path: Path) -> None:
    home_path = tmp_path / "siglum"

    started = runner.invoke(
        app,
        [
            "daemon",
            "start",
            "proxy",
            "--bind",
            "0.0.0.0",
            "--require-v1-auth",
            "--upstream",
            "http://127.0.0.1:1",
            "--port",
            "0",
            "--home",
            str(home_path),
        ],
    )
    try:
        assert started.exit_code == 0, started.output
        assert json.loads(started.stdout)["status"] == "running"
        config = json.loads(
            (home_path / "control-plane" / "daemons" / "proxy.config.json").read_text(
                encoding="utf-8"
            )
        )
        assert config["v1_token_required"] is True
    finally:
        runner.invoke(app, ["daemon", "stop", "proxy", "--home", str(home_path)])


def test_daemon_hook_owned_host_accepts_cli_alias(tmp_path: Path) -> None:
    home_path = tmp_path / "siglum"

    started = runner.invoke(
        app,
        [
            "daemon",
            "start",
            "proxy",
            "--hook-owned-host",
            "claude-code",
            "--upstream",
            "http://127.0.0.1:1",
            "--port",
            "0",
            "--home",
            str(home_path),
        ],
    )
    try:
        assert started.exit_code == 0, started.output
        config = json.loads(
            (home_path / "control-plane" / "daemons" / "proxy.config.json").read_text(
                encoding="utf-8"
            )
        )
        assert config["hook_owned_hosts"] == ["claude_code"]
    finally:
        runner.invoke(app, ["daemon", "stop", "proxy", "--home", str(home_path)])


def test_daemon_status_and_stop_ignore_unowned_live_pid(tmp_path: Path) -> None:
    home_path = tmp_path / "siglum"
    pid_path = home_path / "control-plane" / "daemons" / "proxy.pid"
    pid_path.parent.mkdir(parents=True)
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        pid_path.write_text(str(process.pid), encoding="utf-8")

        status = runner.invoke(app, ["daemon", "status", "proxy", "--home", str(home_path)])
        assert status.exit_code == 0, status.output
        assert json.loads(status.stdout)["status"] == "stopped"

        stopped = runner.invoke(app, ["daemon", "stop", "proxy", "--home", str(home_path)])
        assert stopped.exit_code == 0, stopped.output
        assert json.loads(stopped.stdout)["status"] == "stopped"
        assert process.poll() is None
    finally:
        process.terminate()
        process.wait(timeout=5)
