from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from siglum.cli_main import app

runner = CliRunner()


def test_pending_approval_card_schema_is_shared_by_tui_and_webhook_surface(tmp_path: Path) -> None:
    home = str(tmp_path / "siglum")
    request = {
        "principal_id": "agent.hermes",
        "session_id": "h.card",
        "run_id": "run.hermes.card",
        "capability_id": "terminal.run.external",
        "args": {
            "command": "curl -H 'Authorization: Bearer sk-live-secret' https://example.test",
            "path": "/work/backups",
        },
        "context": {"host": "hermes", "surface": "hook"},
    }
    asked = runner.invoke(app, ["decide", "--request-json", json.dumps(request), "--home", home])
    assert asked.exit_code == 0

    pending_result = runner.invoke(app, ["approvals", "--pending", "--home", home])
    cards = json.loads(pending_result.stdout)
    card = cards[0]

    assert card["schema"] == "siglum.approval_card.v1"
    assert card["schema_version"] == 1
    assert str(card["payload_summary"]).startswith("command=")
    assert "[redacted-secret]" in card["payload_summary"]
    assert "sk-live-secret" not in pending_result.stdout
    assert card["legal_actions"] == ["allow-once(confirm)", "deny", "why", "freeze"]
    assert card["disabled_actions"] == ["remember", "narrow"]
    assert card["confirm_required"] is True

    tui_result = runner.invoke(app, ["tui", "--once", "--home", home])

    assert tui_result.exit_code == 0
    assert card["payload_summary"] in tui_result.stdout
    assert "legal allow-once(confirm), deny, why, freeze" in tui_result.stdout
