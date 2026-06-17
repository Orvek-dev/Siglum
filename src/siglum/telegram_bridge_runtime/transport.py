from __future__ import annotations

import json
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from pydantic import JsonValue

from .models import TelegramCallbackUpdate, TelegramMessage, TelegramPollResult


@dataclass(frozen=True, slots=True)
class TelegramApiError(RuntimeError):
    message: str
    status: int | None = None

    def __str__(self) -> str:
        if self.status is None:
            return self.message
        return "HTTP {0}: {1}".format(self.status, self.message)


class TelegramBotApiClient:
    def __init__(
        self,
        *,
        token: str,
        base_url: str = "https://api.telegram.org",
        timeout_seconds: float = 10.0,
    ) -> None:
        self._token = token
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds

    def send(self, message: TelegramMessage) -> None:
        payload: dict[str, JsonValue] = {
            "chat_id": message.chat_id,
            "text": message.text,
        }
        if message.keyboard:
            payload["reply_markup"] = {
                "inline_keyboard": [
                    [button.to_payload() for button in row] for row in message.keyboard
                ]
            }
        self._post("sendMessage", payload)

    def send_status(self, *, chat_id: str, text: str) -> None:
        self._post("sendMessage", {"chat_id": chat_id, "text": text})

    def answer_callback_query(self, *, callback_query_id: str, text: str) -> None:
        self._post(
            "answerCallbackQuery",
            {"callback_query_id": callback_query_id, "text": text[:180]},
        )

    def get_callback_updates(
        self, *, offset: int | None = None, timeout_seconds: int = 0
    ) -> TelegramPollResult:
        payload: dict[str, JsonValue] = {
            "allowed_updates": ["callback_query"],
            "timeout": timeout_seconds,
        }
        if offset is not None:
            payload["offset"] = offset
        response = self._post("getUpdates", payload)
        result = response.get("result")
        if not isinstance(result, list):
            raise TelegramApiError("Telegram getUpdates returned a malformed result")
        updates: list[TelegramCallbackUpdate] = []
        max_update_id: int | None = None
        for item in result:
            if not isinstance(item, dict):
                continue
            update_id = _int(item.get("update_id"))
            callback = item.get("callback_query")
            if update_id is None or not isinstance(callback, dict):
                continue
            data = _text(callback.get("data"))
            callback_query_id = _text(callback.get("id"))
            chat_id = _chat_id(callback.get("message"))
            if data is None or callback_query_id is None or chat_id is None:
                continue
            updates.append(
                TelegramCallbackUpdate(
                    update_id=update_id,
                    callback_query_id=callback_query_id,
                    chat_id=chat_id,
                    data=data,
                )
            )
            max_update_id = update_id if max_update_id is None else max(max_update_id, update_id)
        return TelegramPollResult(
            updates=tuple(updates),
            next_offset=max_update_id + 1 if max_update_id is not None else None,
        )

    def _post(self, method: str, payload: dict[str, JsonValue]) -> dict[str, JsonValue]:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = Request(
            "{0}/bot{1}/{2}".format(self._base_url, self._token, method),
            data=body,
            headers={"content-type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(request, timeout=self._timeout_seconds) as response:
                raw = response.read()
                status = response.status
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise TelegramApiError(detail or exc.reason, status=exc.code) from exc
        except URLError as exc:
            raise TelegramApiError(str(exc.reason)) from exc
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise TelegramApiError("Telegram Bot API returned non-json response", status=status) from exc
        if not isinstance(parsed, dict):
            raise TelegramApiError("Telegram Bot API returned malformed response", status=status)
        ok = parsed.get("ok")
        if ok is not True:
            description = parsed.get("description")
            message = description if isinstance(description, str) else "Telegram Bot API returned ok=false"
            raise TelegramApiError(message, status=status)
        return parsed


def _text(value: JsonValue | None) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _int(value: JsonValue | None) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _chat_id(value: JsonValue | None) -> str | None:
    if not isinstance(value, dict):
        return None
    chat = value.get("chat")
    if not isinstance(chat, dict):
        return None
    raw = chat.get("id")
    if isinstance(raw, (int, str)) and not isinstance(raw, bool):
        return str(raw)
    return None
