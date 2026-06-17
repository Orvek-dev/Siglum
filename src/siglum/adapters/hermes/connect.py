from __future__ import annotations

import shlex

from pydantic import JsonValue


def hermes_connect_bundle(
    *,
    siglumd_url: str = "http://127.0.0.1:8788",
    pair_code: str = "<run pairing first>",
    default_model: str = "gpt-5.4",
    siglum_bin: str = "siglum",
    siglum_home: str | None = None,
) -> dict[str, JsonValue]:
    """Everything a hermes config needs to ride all three gates, in the schema
    hermes v0.16.x actually accepts.

    Two findings from real dogfood are baked in:
    - hooks are SHELL hooks (``[{command, ...}]``), not HTTP hooks. The command
      reads the tool-call JSON on stdin and returns the decision JSON on stdout
      via ``siglum hook hermes`` — no separate signing dance for the local case.
    - the model goes through a NAMED provider, not a bare ``base_url``. A bare
      loopback base_url makes hermes treat Siglum as a keyless local LLM and send
      ``no-key-required`` upstream; a named provider with ``key_env`` passes the
      real upstream key through Siglum instead.
    """
    pre_hook = _hook_command(siglum_bin=siglum_bin, event="pre", siglum_home=siglum_home)
    post_hook = _hook_command(siglum_bin=siglum_bin, event="post", siglum_home=siglum_home)
    return {
        "config_yaml_patch": {
            "providers": {
                "siglum": {
                    "api": "{0}/v1".format(siglumd_url),
                    "key_env": "OPENAI_API_KEY",
                    "default_model": default_model,
                    "transport": "chat_completions",
                }
            },
            "model": {
                "provider": "siglum",
                "default": default_model,
                "default_headers": {
                    "x-siglum-host": "hermes",
                    "x-siglum-principal": "agent.hermes",
                },
            },
            "mcp_servers": {"siglum-gateway": {"command": [siglum_bin, "gateway"]}},
            "hooks": {
                "pre_tool_call": [{"command": pre_hook, "matcher": "*"}],
                "post_tool_call": [{"command": post_hook, "matcher": "*"}],
            },
        },
        "allowlist": {
            "why": "hermes gates shell hooks behind an explicit allowlist even with hooks_auto_accept",
            "step": "approve once: `hermes --accept-hooks`, or add the two commands to "
            "~/.hermes/shell-hooks-allowlist.json",
        },
        "pairing": {
            "request": "POST {0}/siglum/pair/request {{\"host\": \"hermes\"}}".format(siglumd_url),
            "human_step": "siglum pair --approve <CODE>",
            "never": "do not skip approval — a silent policy-server swap is total compromise",
            "code_hint": pair_code,
        },
        "proxy_note": "run the proxy with `--hook-owned-host hermes` so the tool_call gate "
        "defers soft asks to the blocking pre_tool_call hook (no double prompt)",
        "session_recovery": "GET {0}/siglum/brief?session_id=<sid>&principal_id=agent.hermes".format(
            siglumd_url
        ),
    }


def _hook_command(*, siglum_bin: str, event: str, siglum_home: str | None) -> str:
    parts = [siglum_bin, "hook", "hermes", "--event", event]
    if siglum_home is not None:
        parts.extend(["--home", siglum_home])
    return shlex.join(parts)
