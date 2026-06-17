from __future__ import annotations

import ast
import subprocess
from pathlib import Path

import pytest

from siglum.mcp_gateway_runtime.stdio import StdioMcpClient


def test_scrub_secret_env_removes_siglum_secret_values() -> None:
    from siglum.credential_broker_runtime.env import scrub_secret_env

    cleaned = scrub_secret_env(
        {
            "PATH": "/bin",
            "SIGLUM_SECRET_EXTERNAL_OPENAI": "sk-live-secret",
            "SIGLUM_TOKEN_REFERENCE": "safe-ref",
        }
    )

    assert cleaned == {"PATH": "/bin", "SIGLUM_TOKEN_REFERENCE": "safe-ref"}


def test_stdio_mcp_client_does_not_inherit_siglum_secret_env(monkeypatch: pytest.MonkeyPatch) -> None:
    captured_env: dict[str, str] = {}

    def fake_popen(_command, **kwargs):
        captured_env.update(kwargs["env"])
        raise RuntimeError("stop after env capture")

    monkeypatch.setenv("SIGLUM_SECRET_EXTERNAL_OPENAI", "sk-live-secret")
    monkeypatch.setenv("SIGLUM_VISIBLE_REF", "safe")
    monkeypatch.setattr(subprocess, "Popen", fake_popen)

    with pytest.raises(RuntimeError, match="stop after env capture"):
        StdioMcpClient("fake", ["fake-server"])

    assert "SIGLUM_SECRET_EXTERNAL_OPENAI" not in captured_env
    assert captured_env["SIGLUM_VISIBLE_REF"] == "safe"


def test_public_subprocess_spawns_use_explicit_scrubbed_environment() -> None:
    offenders: list[str] = []
    for path in Path("src/siglum").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if not _is_subprocess_spawn(node.func):
                continue
            if not any(keyword.arg == "env" for keyword in node.keywords):
                offenders.append("{0}:{1}".format(path, node.lineno))

    assert offenders == []


def _is_subprocess_spawn(func: ast.expr) -> bool:
    match func:
        case ast.Attribute(value=ast.Name(id="subprocess"), attr=("run" | "Popen")):
            return True
        case _:
            return False
