from __future__ import annotations

from pydantic import JsonValue


def openclaw_connect_bundle(
    *,
    siglumd_url: str = "http://127.0.0.1:8788",
) -> dict[str, JsonValue]:
    """OpenClaw rides three gates: base_url → proxy (PRIMARY — tool_calls are
    intercepted in the response, since non-exec tools have no pre-hook), MCP →
    gateway, exec → the approval relay (operator client)."""
    return {
        "provider_patch": {
            "baseUrl": "{0}/v1".format(siglumd_url),
            "note": "keys stay in OpenClaw config; the proxy forwards auth headers",
        },
        "mcp_patch": {"servers": {"siglum-gateway": {"command": ["siglum", "gateway"]}}},
        "exec_relay": {
            "subscribe": "exec.approval.requested",
            "resolve": "exec.approval.resolve",
            "operator": "siglumd connects as an operator client and answers with receipts",
        },
        "log_hygiene": (
            "the proxy counts secret-shaped material in responses (OpenClaw "
            ".env/log leakage class) — watch `siglum status` → proxy.secret_findings"
        ),
        "pairing": {
            "request": "POST {0}/siglum/pair/request {{\"host\": \"openclaw\"}}".format(siglumd_url),
            "human_step": "siglum pair --approve <CODE>",
            "never": "no zero-confirm onboarding — a policy-server swap is total compromise",
        },
    }


def siglum_connect_skill(*, siglumd_url: str = "http://127.0.0.1:8788") -> str:
    """The ClawHub-style self-onboarding skill body (markdown)."""
    return (
        "# siglum-connect\n\n"
        "Connect this agent to the Siglum governance control plane.\n\n"
        "1. Point the model provider at the governed proxy: set `baseUrl` to\n"
        "   `{0}/v1` (keep your API keys where they are).\n"
        "2. Replace direct MCP servers with the gateway: `siglum gateway`.\n"
        "3. Request pairing: `POST {0}/siglum/pair/request` with this host's name,\n"
        "   then SHOW THE CODE TO THE HUMAN and wait.\n"
        "4. The human approves with `siglum pair --approve <CODE>`. Never proceed\n"
        "   without it; never reconfigure the policy URL silently.\n"
        "5. Verify: `GET {0}/v1/health` and run one read-only action; check it\n"
        "   appears in `siglum ledger --tail 5`.\n"
    ).format(siglumd_url)
