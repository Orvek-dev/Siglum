from __future__ import annotations

from pathlib import Path

from siglum.adapters.claude_code_hook import ControlPlaneState
from siglum.daemon_runtime import status_proxy_daemon
from siglum.model_runtime.provider_catalog import provider_catalog
from siglum.session_runtime import SessionStore
from siglum.trust_loop_runtime import SQLiteEvidenceLedger


def doctor_report(home: Path) -> dict[str, object]:
    state = ControlPlaneState(home)
    store = SessionStore(home)
    sessions = store.list_sessions()
    chain = SQLiteEvidenceLedger(state.ledger_path).verify_chain()
    daemon = status_proxy_daemon(home=state.root.parent)
    checks = [
        {
            "id": "control_plane.home",
            "status": "pass",
            "detail": "control-plane home resolved at {0}".format(state.root),
        },
        {
            "id": "ledger.chain",
            "status": "pass" if chain.ok else "blocked",
            "detail": "ledger hash chain ok" if chain.ok else "ledger hash chain broken",
        },
        {
            "id": "daemon.proxy",
            "status": "pass" if daemon.status == "running" else "blocked",
            "detail": "proxy daemon {0}".format(daemon.status),
        },
        {
            "id": "connect.hermes",
            "status": "blocked",
            "detail": "run siglum connect hermes --check after starting the proxy",
        },
        {
            "id": "provider.catalog",
            "status": "pass",
            "detail": "{0} provider profiles available".format(len(provider_catalog())),
        },
        {
            "id": "session.store",
            "status": "pass",
            "detail": "SQLite session store initialized at {0}".format(store.path),
        },
        {
            "id": "mcp.default_trust",
            "status": "pass",
            "detail": "unknown MCP servers remain quarantined until reviewed",
        },
        {
            "id": "live.production.claim",
            "status": "blocked",
            "detail": "live production claims require separate live opt-in evidence",
        },
    ]
    doctor_ok = all(check["status"] == "pass" for check in checks)
    return {
        "doctor_ok": doctor_ok,
        "siglum_home": str(state.root),
        "ledger_path": str(state.ledger_path),
        "state_path": str(state.state_path),
        "required_test_command": ".venv/bin/python -m pytest",
        "session_count": len(sessions),
        "checks": checks,
        "operability": {"daemon_proxy": daemon.to_payload()},
        "repair_commands": (
            "siglum daemon start proxy --upstream https://api.openai.com --hook-owned-host hermes",
            "siglum connect hermes --check",
            "siglum tripwire --snapshot",
            ".venv/bin/python -m pytest",
        ),
        "soak_24h_required": True,
        "soak_24h_passed": False,
        "live_production_claimed": False,
    }
