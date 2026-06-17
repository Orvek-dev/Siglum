from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Final

from pydantic import JsonValue

CALLBACK_PREFIX: Final = "z"


class TelegramCallbackAction(str, Enum):
    allow_once = "once"
    allow_once_confirmed = "once-confirmed"
    confirm = "confirm"
    deny = "deny"
    freeze = "freeze"
    remember = "remember"
    why = "why"


@dataclass(frozen=True, slots=True)
class TelegramButton:
    text: str
    callback_data: str

    def to_payload(self) -> dict[str, JsonValue]:
        return {"text": self.text, "callback_data": self.callback_data}


@dataclass(frozen=True, slots=True)
class TelegramMessage:
    chat_id: str
    text: str
    keyboard: tuple[tuple[TelegramButton, ...], ...]

    def to_payload(self) -> dict[str, JsonValue]:
        return {
            "chat_id": self.chat_id,
            "text": self.text,
            "keyboard": [
                [button.to_payload() for button in row] for row in self.keyboard
            ],
        }


@dataclass(frozen=True, slots=True)
class TelegramDeliveryResult:
    pending: int
    delivered: int
    skipped: int
    messages: tuple[TelegramMessage, ...]

    def to_payload(self) -> dict[str, JsonValue]:
        return {
            "pending": self.pending,
            "delivered": self.delivered,
            "skipped": self.skipped,
            "messages": [message.to_payload() for message in self.messages],
        }


@dataclass(frozen=True, slots=True)
class TelegramCallbackUpdate:
    update_id: int
    callback_query_id: str
    chat_id: str
    data: str


@dataclass(frozen=True, slots=True)
class TelegramPollResult:
    updates: tuple[TelegramCallbackUpdate, ...]
    next_offset: int | None

    def to_payload(self) -> dict[str, JsonValue]:
        payload: dict[str, JsonValue] = {"updates": len(self.updates)}
        if self.next_offset is not None:
            payload["next_offset"] = self.next_offset
        return payload


@dataclass(frozen=True, slots=True)
class TelegramCycleResult:
    delivery: TelegramDeliveryResult
    updates_handled: int
    next_offset: int | None
    callbacks: tuple[TelegramCallbackResult, ...]

    def to_payload(self) -> dict[str, JsonValue]:
        payload: dict[str, JsonValue] = {
            "delivery": self.delivery.to_payload(),
            "updates_handled": self.updates_handled,
            "callbacks": [callback.to_payload() for callback in self.callbacks],
        }
        if self.next_offset is not None:
            payload["next_offset"] = self.next_offset
        return payload


@dataclass(frozen=True, slots=True)
class TelegramCallback:
    action: TelegramCallbackAction
    token: str


@dataclass(frozen=True, slots=True)
class TelegramCallbackResult:
    status: str
    message: str
    parked_action_id: str | None = None
    payload: dict[str, JsonValue] | None = None

    def to_payload(self) -> dict[str, JsonValue]:
        result: dict[str, JsonValue] = {"status": self.status, "message": self.message}
        if self.parked_action_id is not None:
            result["parked_action_id"] = self.parked_action_id
        if self.payload is not None:
            result["payload"] = self.payload
        return result
