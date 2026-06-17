from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol, assert_never

from siglum.adapters.claude_code_hook.state import ControlPlaneState
from siglum.cli_runtime.approval_resolution import resolve_parked_payload
from siglum.operator_inbox_runtime import pending_card
from siglum.trust_loop_runtime import SQLiteApprovalQueue, SQLiteControlPlaneStore

from .models import (
    TelegramCallback,
    TelegramCallbackAction,
    TelegramCallbackResult,
    TelegramCallbackUpdate,
    TelegramCycleResult,
    TelegramDeliveryResult,
    TelegramMessage,
    TelegramPollResult,
)
from .rendering import approval_message, callback_from_data, confirmation_message
from .store import (
    mark_sent_to_chat,
    parked_for_token,
    save_telegram_update_offset,
    sent_to_chat,
    telegram_update_offset,
    token_for_parked,
)


class TelegramSender(Protocol):
    def send(self, message: TelegramMessage) -> None: ...


class TelegramPollingClient(TelegramSender, Protocol):
    def get_callback_updates(
        self, *, offset: int | None = None, timeout_seconds: int = 0
    ) -> TelegramPollResult: ...

    def answer_callback_query(self, *, callback_query_id: str, text: str) -> None: ...

    def send_status(self, *, chat_id: str, text: str) -> None: ...


class FakeTelegramSender:
    def __init__(self) -> None:
        self.messages: list[TelegramMessage] = []

    def send(self, message: TelegramMessage) -> None:
        self.messages.append(message)


class TelegramBridge:
    def __init__(self, *, home: Path, allowed_chat_ids: tuple[str, ...]) -> None:
        self._home = home
        state = ControlPlaneState(home)
        self._store = SQLiteControlPlaneStore(state.state_path)
        self._queue = SQLiteApprovalQueue(self._store)
        self._allowed_chat_ids = frozenset(allowed_chat_ids)

    def deliver_pending(
        self, *, chat_id: str, sender: TelegramSender
    ) -> TelegramDeliveryResult:
        rows = self._queue.pending(now=datetime.now(timezone.utc))
        delivered: list[TelegramMessage] = []
        skipped = 0
        for parked in rows:
            if sent_to_chat(self._store, chat_id=chat_id, parked_action_id=parked.parked_action_id):
                skipped += 1
                continue
            token = token_for_parked(self._store, parked.parked_action_id)
            message = approval_message(
                card=pending_card(parked),
                token=token,
                chat_id=chat_id,
                parked_tail=parked.parked_action_id[-6:],
            )
            sender.send(message)
            mark_sent_to_chat(
                self._store,
                chat_id=chat_id,
                parked_action_id=parked.parked_action_id,
            )
            delivered.append(message)
        return TelegramDeliveryResult(
            pending=len(rows),
            delivered=len(delivered),
            skipped=skipped,
            messages=tuple(delivered),
        )

    def run_cycle(
        self, *, chat_id: str, client: TelegramPollingClient, timeout_seconds: int = 0
    ) -> TelegramCycleResult:
        delivery = self.deliver_pending(chat_id=chat_id, sender=client)
        poll = client.get_callback_updates(
            offset=telegram_update_offset(self._store), timeout_seconds=timeout_seconds
        )
        callbacks: list[TelegramCallbackResult] = []
        for update in poll.updates:
            result = self._handle_update(update, client=client)
            callbacks.append(result)
        if poll.next_offset is not None:
            save_telegram_update_offset(self._store, poll.next_offset)
        return TelegramCycleResult(
            delivery=delivery,
            updates_handled=len(callbacks),
            next_offset=poll.next_offset,
            callbacks=tuple(callbacks),
        )

    def handle_callback(self, *, chat_id: str, callback_data: str) -> TelegramCallbackResult:
        if chat_id not in self._allowed_chat_ids:
            return TelegramCallbackResult(status="rejected", message="chat_not_allowed")
        callback = callback_from_data(callback_data)
        if callback is None:
            return TelegramCallbackResult(status="rejected", message="invalid_callback")
        parked_action_id = parked_for_token(self._store, callback.token)
        if parked_action_id is None:
            return TelegramCallbackResult(status="rejected", message="unknown_token")
        return self._dispatch_callback(callback, parked_action_id=parked_action_id)

    def _dispatch_callback(
        self, callback: TelegramCallback, *, parked_action_id: str
    ) -> TelegramCallbackResult:
        try:
            parked = self._queue.get(parked_action_id)
        except KeyError:
            return TelegramCallbackResult(status="rejected", message="unknown_parked_action")
        card = pending_card(parked)
        confirm_required = bool(card.get("confirm_required"))
        match callback.action:
            case TelegramCallbackAction.confirm:
                return TelegramCallbackResult(
                    status="confirmation_required",
                    message="Confirm once for irreversible/high-risk action {0}".format(
                        parked.action.capability_id
                    ),
                    parked_action_id=parked_action_id,
                )
            case TelegramCallbackAction.allow_once:
                if confirm_required:
                    return TelegramCallbackResult(
                        status="confirmation_required",
                        message="irreversible action requires z:once-confirmed",
                        parked_action_id=parked_action_id,
                    )
                return self._resolve(parked_action_id, deny=False, remember=False)
            case TelegramCallbackAction.allow_once_confirmed:
                return self._resolve(parked_action_id, deny=False, remember=False)
            case TelegramCallbackAction.remember:
                if confirm_required:
                    return TelegramCallbackResult(
                        status="rejected",
                        message="remember_disabled_for_hard_risk",
                        parked_action_id=parked_action_id,
                    )
                return self._resolve(parked_action_id, deny=False, remember=True)
            case TelegramCallbackAction.deny:
                return self._resolve(parked_action_id, deny=True, remember=False)
            case TelegramCallbackAction.freeze:
                result = self._resolve(parked_action_id, deny=True, remember=False)
                return TelegramCallbackResult(
                    status="frozen",
                    message="host_action_rejected_operator_freeze_requested",
                    parked_action_id=parked_action_id,
                    payload=result.payload,
                )
            case TelegramCallbackAction.why:
                return TelegramCallbackResult(
                    status="why",
                    message="run: siglum why --parked {0}".format(parked_action_id),
                    parked_action_id=parked_action_id,
                )
            case unreachable:
                assert_never(unreachable)

    def _handle_update(
        self, update: TelegramCallbackUpdate, *, client: TelegramPollingClient
    ) -> TelegramCallbackResult:
        callback = callback_from_data(update.data)
        result = self.handle_callback(chat_id=update.chat_id, callback_data=update.data)
        client.answer_callback_query(
            callback_query_id=update.callback_query_id,
            text=result.message,
        )
        if result.status == "confirmation_required" and callback is not None:
            client.send(
                confirmation_message(
                    chat_id=update.chat_id,
                    token=callback.token,
                    text=result.message,
                )
            )
        elif result.status != "rejected":
            client.send_status(chat_id=update.chat_id, text=_status_text(result))
        return result

    def _resolve(
        self, parked_action_id: str, *, deny: bool, remember: bool
    ) -> TelegramCallbackResult:
        payload = resolve_parked_payload(
            parked_action_id,
            deny=deny,
            confirm=True,
            narrow_path=None,
            remember=remember,
            remember_hours=8,
            home=self._home,
        )
        return TelegramCallbackResult(
            status=str(payload.get("status", "unknown")),
            message="resolved",
            parked_action_id=parked_action_id,
            payload=payload,
        )


def _status_text(result: TelegramCallbackResult) -> str:
    if result.parked_action_id is None:
        return "Siglum: {0}".format(result.message)
    return "Siglum: {0} {1}".format(result.status, result.parked_action_id[-6:])
