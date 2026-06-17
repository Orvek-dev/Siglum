from __future__ import annotations

import hashlib
import hmac
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from typer.testing import CliRunner

from siglum.cli_main import app

runner = CliRunner()


def test_webhook_requires_hmac_when_secret_is_configured(tmp_path: Path) -> None:
    home = str(tmp_path / "siglum")
    runner.invoke(app, ["decide", "--request-json", _decide_req("fs.write"), "--home", home])
    received: list[dict[str, object]] = []
    server = _SignedWebhookServer(secret="topsecret", received=received)
    server.start()
    try:
        result = runner.invoke(
            app,
            ["notify", "--webhook", server.url, "--webhook-secret", "topsecret", "--home", home],
        )
    finally:
        server.shutdown()

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["delivered"] == 1
    assert received[0]["cards"][0]["capability_id"] == "fs.write"
    assert str(received[0]["signature"]).startswith("sha256=")


def test_tripwire_rejects_symlink_escape_paths(tmp_path: Path) -> None:
    home = str(tmp_path / "siglum")
    runner.invoke(app, ["init", "--home", home])
    snap = runner.invoke(app, ["tripwire", "--snapshot", "--home", home])
    assert snap.exit_code == 0
    outside = tmp_path / "outside.txt"
    outside.write_text("not siglum state", encoding="utf-8")
    grants = tmp_path / "siglum" / "control-plane" / "grants.json"
    grants.unlink(missing_ok=True)
    grants.symlink_to(outside)

    result = runner.invoke(app, ["tripwire", "--check", "--home", home])

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    changed_paths = {str(item["path"]) for item in payload["changed"]}
    assert all(not path.endswith("state.sqlite3") for path in changed_paths)
    assert all(not path.endswith("ledger.sqlite3") for path in changed_paths)
    changed = next(item for item in payload["changed"] if item["path"].endswith("grants.json"))
    assert changed["after"] == "<unsafe-symlink-escape>"


def test_tripwire_fail_on_change_exits_nonzero(tmp_path: Path) -> None:
    home = str(tmp_path / "siglum")
    runner.invoke(app, ["init", "--home", home])
    runner.invoke(app, ["tripwire", "--snapshot", "--home", home])
    grants = tmp_path / "siglum" / "control-plane" / "grants.json"
    grants.write_text("[]\n", encoding="utf-8")

    result = runner.invoke(app, ["tripwire", "--check", "--fail-on-change", "--home", home])

    assert result.exit_code == 1
    payload = json.loads(result.stdout)
    changed_paths = {str(item["path"]) for item in payload["changed"]}
    assert all(not path.endswith("state.sqlite3") for path in changed_paths)
    assert all(not path.endswith("ledger.sqlite3") for path in changed_paths)
    assert any(item["path"].endswith("grants.json") for item in payload["changed"])


def _decide_req(capability_id: str) -> str:
    return json.dumps(
        {
            "principal_id": "agent.test",
            "session_id": "security.sess",
            "run_id": "run.security",
            "capability_id": capability_id,
            "args": {"path": "/work/security.py"},
            "context": {"host": "console", "surface": "console"},
        }
    )


class _SignedWebhookServer:
    def __init__(self, *, secret: str, received: list[dict[str, object]]) -> None:
        self._secret = secret.encode("utf-8")
        self._received = received
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        host, port = self._server.server_address
        return "http://{0}:{1}/notify".format(host, port)

    def start(self) -> None:
        self._thread.start()

    def shutdown(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=2)

    def _handler(self):
        secret = self._secret
        received = self._received

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("content-length", "0"))
                body = self.rfile.read(length)
                expected = "sha256={0}".format(hmac.new(secret, body, hashlib.sha256).hexdigest())
                signature = self.headers.get("x-siglum-signature", "")
                if signature != expected:
                    self.send_response(401)
                    self.end_headers()
                    return
                decoded = json.loads(body.decode("utf-8"))
                decoded["signature"] = signature
                received.append(decoded)
                self.send_response(204)
                self.end_headers()

            def log_message(self, _format: str, *_args: object) -> None:
                return

        return Handler
