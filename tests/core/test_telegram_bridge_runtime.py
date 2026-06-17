from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from typer.testing import CliRunner

from siglum.cli_main import app
from siglum.telegram_bridge_runtime import FakeTelegramSender, TelegramBridge

runner = CliRunner()


def test_telegram_bridge_delivers_shared_card_once_after_restart(tmp_path: Path) -> None:
    home = tmp_path / "siglum"
    asked = _ask(home, "terminal.run.external", path="/work/backups")
    first_sender = FakeTelegramSender()
    first = TelegramBridge(home=home, allowed_chat_ids=("42",)).deliver_pending(
        chat_id="42", sender=first_sender
    )

    second_sender = FakeTelegramSender()
    second = TelegramBridge(home=home, allowed_chat_ids=("42",)).deliver_pending(
        chat_id="42", sender=second_sender
    )

    assert first.delivered == 1
    assert second.delivered == 0
    assert second.skipped == 1
    assert asked["parked_action_id"][-6:] in first_sender.messages[0].text
    assert "sk-live-secret" not in first_sender.messages[0].text
    assert "[redacted-secret]" in first_sender.messages[0].text
    callbacks = {
        button.callback_data for row in first_sender.messages[0].keyboard for button in row
    }
    assert any(value.startswith("z:confirm:") for value in callbacks)
    assert not any(value.startswith("z:once:") for value in callbacks)
    assert all(len(value) <= 64 for value in callbacks)


def test_telegram_bridge_requires_confirm_then_approves_once(tmp_path: Path) -> None:
    home = tmp_path / "siglum"
    request = _request("terminal.run.external", path="/work/backups")
    asked = _ask_raw(home, request)
    sender = FakeTelegramSender()
    bridge = TelegramBridge(home=home, allowed_chat_ids=("42",))
    bridge.deliver_pending(chat_id="42", sender=sender)
    token = _callback_token(sender.messages[0], prefix="z:confirm:")

    confirm = bridge.handle_callback(chat_id="42", callback_data="z:confirm:{0}".format(token))
    approved = bridge.handle_callback(
        chat_id="42", callback_data="z:once-confirmed:{0}".format(token)
    )
    retry = json.loads(
        runner.invoke(app, ["decide", "--request-json", json.dumps(request), "--home", str(home)]).stdout
    )

    assert confirm.status == "confirmation_required"
    assert "irreversible" in confirm.message
    assert approved.status == "approved"
    assert approved.parked_action_id == asked["parked_action_id"]
    assert retry["decision"] == "auto"
    assert retry["reason"] == "covered_by_replay_once"


def test_telegram_bridge_rejects_unallowed_chat_without_resolving(tmp_path: Path) -> None:
    home = tmp_path / "siglum"
    _ask(home, "fs.write", path="/work/a.py")
    sender = FakeTelegramSender()
    bridge = TelegramBridge(home=home, allowed_chat_ids=("42",))
    bridge.deliver_pending(chat_id="42", sender=sender)
    token = _callback_token(sender.messages[0], prefix="z:once:")

    result = bridge.handle_callback(chat_id="777", callback_data="z:once:{0}".format(token))
    pending = json.loads(runner.invoke(app, ["approvals", "--pending", "--home", str(home)]).stdout)

    assert result.status == "rejected"
    assert result.message == "chat_not_allowed"
    assert len(pending) == 1


def test_telegram_bridge_fake_smoke_cli_outputs_messages(tmp_path: Path) -> None:
    home = tmp_path / "siglum"
    _ask(home, "fs.write", path="/work/a.py")

    result = runner.invoke(
        app,
        [
            "telegram-bridge",
            "--fake-smoke",
            "--chat-id",
            "42",
            "--allow-chat-id",
            "42",
            "--home",
            str(home),
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["delivered"] == 1
    assert payload["messages"][0]["chat_id"] == "42"
    assert "fs.write" in payload["messages"][0]["text"]


def test_telegram_bridge_poll_once_uses_bot_api_transport(tmp_path: Path) -> None:
    home = tmp_path / "siglum"
    request = _request("fs.write", path="/work/a.py")
    _ask_raw(home, request)
    with _BotApiServer() as server:
        result = runner.invoke(
            app,
            [
                "telegram-bridge",
                "--poll-once",
                "--chat-id",
                "42",
                "--allow-chat-id",
                "42",
                "--bot-token-env",
                "SIGLUM_TEST_TELEGRAM_TOKEN",
                "--telegram-api-base-url",
                server.url,
                "--timeout-seconds",
                "0",
                "--home",
                str(home),
            ],
            env={"SIGLUM_TEST_TELEGRAM_TOKEN": "test-token"},
        )

    assert result.exit_code == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["delivery"]["delivered"] == 1
    assert payload["updates_handled"] == 1
    assert server.paths == [
        "/bottest-token/sendMessage",
        "/bottest-token/getUpdates",
        "/bottest-token/answerCallbackQuery",
        "/bottest-token/sendMessage",
    ]
    retry = json.loads(
        runner.invoke(app, ["decide", "--request-json", json.dumps(request), "--home", str(home)]).stdout
    )
    assert retry["decision"] == "auto"
    assert retry["reason"] == "covered_by_replay_once"


def _ask(home: Path, capability_id: str, *, path: str) -> dict[str, object]:
    return _ask_raw(home, _request(capability_id, path=path))


def _ask_raw(home: Path, request: dict[str, object]) -> dict[str, object]:
    result = runner.invoke(
        app, ["decide", "--request-json", json.dumps(request), "--home", str(home)]
    )
    assert result.exit_code == 0
    asked = json.loads(result.stdout)
    assert asked["decision"] == "ask"
    return asked


def _request(capability_id: str, *, path: str) -> dict[str, object]:
    return {
        "principal_id": "agent.hermes",
        "session_id": "h.tg",
        "run_id": "run.hermes.tg",
        "capability_id": capability_id,
        "args": {
            "command": "curl -H 'Authorization: Bearer sk-live-secret' https://example.test",
            "path": path,
        },
        "context": {"host": "hermes", "surface": "hook"},
    }


def _callback_token(message, *, prefix: str) -> str:
    for row in message.keyboard:
        for button in row:
            if button.callback_data.startswith(prefix):
                return button.callback_data.removeprefix(prefix)
    raise AssertionError("missing callback prefix {0}".format(prefix))


class _BotApiServer:
    def __enter__(self) -> _BotApiServer:
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _BotApiHandler)
        self._server.paths = []
        self._server.callback_data = None
        self._server.chat_id = "42"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        host, port = self._server.server_address
        self.url = "http://{0}:{1}".format(host, port)
        return self

    def __exit__(self, *_exc: object) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)

    @property
    def paths(self) -> list[str]:
        return list(self._server.paths)


class _BotApiHandler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        body = _read_json(self)
        self.server.paths.append(self.path)
        if self.path.endswith("/sendMessage"):
            markup = body.get("reply_markup")
            if isinstance(markup, dict) and self.server.callback_data is None:
                keyboard = markup.get("inline_keyboard")
                if isinstance(keyboard, list) and keyboard and isinstance(keyboard[0], list):
                    button = keyboard[0][0]
                    if isinstance(button, dict):
                        self.server.callback_data = button.get("callback_data")
            _send_json(self, {"ok": True, "result": {"message_id": len(self.server.paths)}})
            return
        if self.path.endswith("/getUpdates"):
            callback_data = self.server.callback_data
            updates: list[dict[str, Any]] = []
            if isinstance(callback_data, str):
                updates.append(
                    {
                        "update_id": 7,
                        "callback_query": {
                            "id": "callback-7",
                            "data": callback_data,
                            "message": {"chat": {"id": self.server.chat_id}},
                        },
                    }
                )
            _send_json(self, {"ok": True, "result": updates})
            return
        if self.path.endswith("/answerCallbackQuery"):
            _send_json(self, {"ok": True, "result": True})
            return
        _send_json(self, {"ok": False, "description": "not found"}, status=404)

    def log_message(self, _format: str, *_args: object) -> None:
        return


def _read_json(handler: BaseHTTPRequestHandler) -> dict[str, Any]:
    length = int(handler.headers.get("content-length", "0"))
    raw = handler.rfile.read(length)
    parsed = json.loads(raw.decode("utf-8")) if raw else {}
    assert isinstance(parsed, dict)
    return parsed


def _send_json(
    handler: BaseHTTPRequestHandler, payload: dict[str, Any], *, status: int = 200
) -> None:
    body = json.dumps(payload).encode("utf-8")
    handler.send_response(status)
    handler.send_header("content-type", "application/json")
    handler.send_header("content-length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)
