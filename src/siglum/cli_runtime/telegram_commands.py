from __future__ import annotations

import os
import time
from pathlib import Path

import typer

from .context import default_home, echo_json


def register_telegram_commands(app: typer.Typer) -> None:
    @app.command("telegram-bridge", help="Render or handle Telegram approval cards.")
    def telegram_bridge(
        fake_smoke: bool = typer.Option(False, "--fake-smoke"),
        poll_once: bool = typer.Option(False, "--poll-once"),
        poll_forever: bool = typer.Option(False, "--poll-forever"),
        chat_id: str = typer.Option(..., "--chat-id"),
        allow_chat_id: list[str] = typer.Option([], "--allow-chat-id"),
        callback: str | None = typer.Option(None, "--callback"),
        bot_token_env: str = typer.Option("TELEGRAM_BOT_TOKEN", "--bot-token-env"),
        telegram_api_base_url: str = typer.Option(
            "https://api.telegram.org", "--telegram-api-base-url"
        ),
        timeout_seconds: int = typer.Option(0, "--timeout-seconds"),
        interval_seconds: float = typer.Option(2.0, "--interval-seconds"),
        home: Path | None = typer.Option(None, "--home"),
    ) -> None:
        from siglum.telegram_bridge_runtime import (
            FakeTelegramSender,
            TelegramBotApiClient,
            TelegramBridge,
        )

        bridge = TelegramBridge(
            home=home if home is not None else default_home(),
            allowed_chat_ids=tuple(allow_chat_id),
        )
        if callback is not None:
            echo_json(bridge.handle_callback(chat_id=chat_id, callback_data=callback).to_payload())
            return
        if fake_smoke:
            sender = FakeTelegramSender()
            result = bridge.deliver_pending(chat_id=chat_id, sender=sender)
            echo_json(result.to_payload())
            return
        if poll_once and poll_forever:
            raise typer.BadParameter("use only one of --poll-once or --poll-forever")
        if not poll_once and not poll_forever:
            raise typer.BadParameter("use --fake-smoke, --callback, --poll-once, or --poll-forever")
        token = os.environ.get(bot_token_env, "").strip()
        if not token:
            raise typer.BadParameter("{0} is required".format(bot_token_env))
        client = TelegramBotApiClient(token=token, base_url=telegram_api_base_url)
        if poll_once:
            echo_json(
                bridge.run_cycle(
                    chat_id=chat_id,
                    client=client,
                    timeout_seconds=timeout_seconds,
                ).to_payload()
            )
            return
        while True:
            echo_json(
                bridge.run_cycle(
                    chat_id=chat_id,
                    client=client,
                    timeout_seconds=timeout_seconds,
                ).to_payload()
            )
            time.sleep(max(0.2, interval_seconds))
