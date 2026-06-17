from __future__ import annotations

import hashlib
from typing import Final

from siglum.trust_loop_runtime import SQLiteControlPlaneStore

_TOKEN_TO_PARKED: Final = "telegram:token:"
_PARKED_TO_TOKEN: Final = "telegram:parked:"
_SENT: Final = "telegram:sent:"
_UPDATE_OFFSET: Final = "telegram:update_offset"


def token_for_parked(store: SQLiteControlPlaneStore, parked_action_id: str) -> str:
    existing = store.kv_get(_PARKED_TO_TOKEN + parked_action_id)
    if existing is not None:
        return existing
    base = hashlib.sha256(parked_action_id.encode("utf-8")).hexdigest()[:12]
    token = _unused_token(store, base=base, parked_action_id=parked_action_id)
    store.kv_set(_PARKED_TO_TOKEN + parked_action_id, token)
    store.kv_set(_TOKEN_TO_PARKED + token, parked_action_id)
    return token


def parked_for_token(store: SQLiteControlPlaneStore, token: str) -> str | None:
    return store.kv_get(_TOKEN_TO_PARKED + token)


def sent_to_chat(store: SQLiteControlPlaneStore, *, chat_id: str, parked_action_id: str) -> bool:
    return store.kv_get(_sent_key(chat_id=chat_id, parked_action_id=parked_action_id)) == "1"


def mark_sent_to_chat(store: SQLiteControlPlaneStore, *, chat_id: str, parked_action_id: str) -> None:
    store.kv_set(_sent_key(chat_id=chat_id, parked_action_id=parked_action_id), "1")


def telegram_update_offset(store: SQLiteControlPlaneStore) -> int | None:
    raw = store.kv_get(_UPDATE_OFFSET)
    if raw is None:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def save_telegram_update_offset(store: SQLiteControlPlaneStore, offset: int) -> None:
    store.kv_set(_UPDATE_OFFSET, str(offset))


def _unused_token(
    store: SQLiteControlPlaneStore, *, base: str, parked_action_id: str
) -> str:
    current = store.kv_get(_TOKEN_TO_PARKED + base)
    if current is None or current == parked_action_id:
        return base
    suffix = store.next_counter("telegram_token_collision_seq")
    return "{0}{1:x}".format(base[:10], suffix)


def _sent_key(*, chat_id: str, parked_action_id: str) -> str:
    return "{0}{1}:{2}".format(_SENT, chat_id, parked_action_id)
