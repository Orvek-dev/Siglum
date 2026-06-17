from __future__ import annotations

from typing import Mapping

from pydantic import JsonValue

from .models import (
    CALLBACK_PREFIX,
    TelegramButton,
    TelegramCallback,
    TelegramCallbackAction,
    TelegramMessage,
)


def approval_message(
    *, card: Mapping[str, JsonValue], token: str, chat_id: str, parked_tail: str
) -> TelegramMessage:
    text = "\n".join(
        (
            "Siglum approval required",
            "id {0} / {1}/{2}".format(
                parked_tail,
                _text(card.get("host"), "?"),
                _text(card.get("session_id"), "?"),
            ),
            "what {0}".format(_text(card.get("capability_id"), "?")),
            "risk {0}/{1}".format(
                _text(card.get("risk"), "?"),
                _text(card.get("reversibility"), "?"),
            ),
            "payload {0}".format(_text(card.get("payload_summary"), "{}")),
            "effect {0}".format(_text(card.get("approval_effect"), "?")),
        )
    )
    return TelegramMessage(
        chat_id=chat_id,
        text=text,
        keyboard=_keyboard_for(card=card, token=token),
    )


def confirmation_message(*, chat_id: str, token: str, text: str) -> TelegramMessage:
    return TelegramMessage(
        chat_id=chat_id,
        text=text,
        keyboard=(
            (_button("Allow once", TelegramCallbackAction.allow_once_confirmed, token),),
            (
                _button("Deny", TelegramCallbackAction.deny, token),
                _button("Freeze", TelegramCallbackAction.freeze, token),
            ),
        ),
    )


def callback_from_data(data: str) -> TelegramCallback | None:
    parts = data.split(":")
    if len(parts) != 3 or parts[0] != CALLBACK_PREFIX:
        return None
    action = _action_from_text(parts[1])
    if action is None or not parts[2]:
        return None
    return TelegramCallback(action=action, token=parts[2])


def _keyboard_for(
    *, card: Mapping[str, JsonValue], token: str
) -> tuple[tuple[TelegramButton, ...], ...]:
    if bool(card.get("confirm_required")):
        return (
            (_button("Confirm once", TelegramCallbackAction.confirm, token),),
            (
                _button("Deny", TelegramCallbackAction.deny, token),
                _button("Freeze", TelegramCallbackAction.freeze, token),
            ),
            (_button("Why", TelegramCallbackAction.why, token),),
        )
    return (
        (
            _button("Allow once", TelegramCallbackAction.allow_once, token),
            _button("Remember", TelegramCallbackAction.remember, token),
        ),
        (
            _button("Deny", TelegramCallbackAction.deny, token),
            _button("Freeze", TelegramCallbackAction.freeze, token),
        ),
        (_button("Why", TelegramCallbackAction.why, token),),
    )


def _button(text: str, action: TelegramCallbackAction, token: str) -> TelegramButton:
    return TelegramButton(
        text=text,
        callback_data="{0}:{1}:{2}".format(CALLBACK_PREFIX, action.value, token),
    )


def _action_from_text(value: str) -> TelegramCallbackAction | None:
    try:
        return TelegramCallbackAction(value)
    except ValueError:
        return None


def _text(value: JsonValue | None, default: str) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else default
