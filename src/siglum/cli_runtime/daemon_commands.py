from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import assert_never

import typer

from .context import echo_json, is_loopback, state_for_home


class DaemonCommand(str, Enum):
    start = "start"
    status = "status"
    logs = "logs"
    stop = "stop"


def register_daemon_commands(app: typer.Typer) -> None:
    @app.command("daemon", help="Manage local Siglum background services.")
    def daemon(
        command: DaemonCommand = typer.Argument(..., help="start | status | logs | stop"),
        target: str = typer.Argument("proxy", help="Background service target: proxy."),
        upstream: str = typer.Option("https://api.openai.com", "--upstream"),
        bind: str = typer.Option("127.0.0.1", "--bind"),
        port: int = typer.Option(8788, "--port"),
        require_v1_auth: bool = typer.Option(
            False,
            "--require-v1-auth",
            help="Require an x-siglum-v1-token on /v1 requests.",
        ),
        unsafe_no_v1_auth: bool = typer.Option(
            False,
            "--unsafe-no-v1-auth",
            help="Allow a non-loopback bind with NO /v1 auth.",
        ),
        hook_owned_host: list[str] = typer.Option([], "--hook-owned-host"),
        home: Path | None = typer.Option(None, "--home"),
    ) -> None:
        if target != "proxy":
            raise typer.BadParameter("unsupported daemon target: {0}".format(target))
        if not is_loopback(bind) and not require_v1_auth and not unsafe_no_v1_auth:
            raise typer.BadParameter(
                "non-loopback --bind {0} exposes /v1 with no auth; pass --require-v1-auth "
                "(issue tokens with `siglum pair --issue-v1-token <host>`) or --unsafe-no-v1-auth "
                "to accept the risk".format(bind)
            )
        from siglum.decision_api_runtime import HostKind
        from siglum.daemon_runtime import (
            DaemonStartError,
            start_proxy_daemon,
            status_proxy_daemon,
            stop_proxy_daemon,
            tail_proxy_log,
        )

        try:
            owned = tuple(
                HostKind(host.strip().lower().replace("-", "_")).value
                for host in hook_owned_host
            )
        except ValueError as exc:
            raise typer.BadParameter("unknown --hook-owned-host: {0}".format(exc)) from exc
        state = state_for_home(home)
        match command:
            case DaemonCommand.start:
                try:
                    status = start_proxy_daemon(
                        home=state.root.parent,
                        upstream=upstream,
                        bind=bind,
                        port=port,
                        v1_token_required=require_v1_auth,
                        hook_owned_hosts=owned,
                    )
                except DaemonStartError as exc:
                    payload = exc.status.to_payload()
                    payload["error"] = str(exc)
                    echo_json(payload)
                    raise typer.Exit(code=1) from exc
                echo_json(status.to_payload())
            case DaemonCommand.status:
                echo_json(status_proxy_daemon(home=state.root.parent).to_payload())
            case DaemonCommand.logs:
                echo_json(tail_proxy_log(home=state.root.parent))
            case DaemonCommand.stop:
                echo_json(stop_proxy_daemon(home=state.root.parent).to_payload())
            case unreachable:
                assert_never(unreachable)
