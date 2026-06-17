from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from siglum.cli_main import app
from siglum.doctor_runtime import doctor_report

runner = CliRunner()


def test_ulw_a_doctor_reports_public_operability(tmp_path: Path) -> None:
    home = tmp_path / "siglum"

    payload = doctor_report(home)

    assert payload["doctor_ok"] is False
    assert payload["siglum_home"] == str(home / "control-plane")
    assert payload["required_test_command"] == ".venv/bin/python -m pytest"
    assert payload["live_production_claimed"] is False
    assert payload["operability"]["daemon_proxy"]["status"] == "stopped"
    check_ids = {item["id"] for item in payload["checks"]}
    assert {"control_plane.home", "ledger.chain", "daemon.proxy", "connect.hermes"}.issubset(check_ids)
    assert any("siglum daemon start proxy" in item for item in payload["repair_commands"])


def test_ulw_a_doctor_keeps_live_claim_blocked_without_soak(tmp_path: Path) -> None:
    payload = doctor_report(tmp_path / "siglum")

    assert payload["doctor_ok"] is False
    assert payload["soak_24h_required"] is True
    assert payload["soak_24h_passed"] is False
    assert payload["live_production_claimed"] is False
    claim = next(item for item in payload["checks"] if item["id"] == "live.production.claim")
    assert claim["status"] == "blocked"


def test_doctor_cli_reports_json_repair_guidance(tmp_path: Path) -> None:
    result = runner.invoke(app, ["doctor", "--home", str(tmp_path / "siglum")])

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["doctor_ok"] is False
    assert any("siglum connect hermes --check" in item for item in payload["repair_commands"])


def test_doctor_cli_uses_single_control_plane_root(tmp_path: Path) -> None:
    result = runner.invoke(app, ["doctor", "--home", str(tmp_path / "siglum")])

    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["siglum_home"].endswith("/siglum/control-plane")
    assert "/control-plane/control-plane" not in payload["siglum_home"]
