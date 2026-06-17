from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Final, Mapping

from pydantic import JsonValue

from siglum.status_runtime.readiness import DetectorSummary, SoakEvidence

_WEEK_SECONDS: Final = 7 * 24 * 60 * 60


def decision_mix(records: tuple[dict[str, JsonValue], ...]) -> dict[str, int]:
    mix: dict[str, int] = {}
    for item in records:
        if str(item.get("kind", "")) != "decision_receipt":
            continue
        payload = _payload(item)
        decision = str(payload.get("decision", "unknown"))
        mix[decision] = mix.get(decision, 0) + 1
    return mix


def normal_activity_label(records: tuple[dict[str, JsonValue], ...]) -> str:
    mix = decision_mix(records)
    return "normal auto {0} notify {1}".format(
        mix.get("auto", 0),
        mix.get("notify", 0),
    )


def weekly_asks_label(records: tuple[dict[str, JsonValue], ...], *, now: datetime) -> str:
    return "asks/wk {0}".format(_weekly_ask_counts(records, now=now)[0])


def top_weekly_ask_label(records: tuple[dict[str, JsonValue], ...], *, now: datetime) -> str:
    _, by_capability = _weekly_ask_counts(records, now=now)
    if not by_capability:
        return "top ask none"
    capability_id, count = sorted(
        by_capability.items(),
        key=lambda item: (-item[1], item[0]),
    )[0]
    return "top ask {0} {1}/wk".format(capability_id, count)


def _weekly_ask_counts(
    records: tuple[dict[str, JsonValue], ...], *, now: datetime
) -> tuple[int, dict[str, int]]:
    cutoff = now - timedelta(seconds=_WEEK_SECONDS)
    count = 0
    by_capability: dict[str, int] = {}
    for item in records:
        if str(item.get("kind", "")) != "decision_receipt":
            continue
        payload = _payload(item)
        if payload.get("decision") != "ask":
            continue
        created = _created_at(item)
        if created is not None and created >= cutoff:
            count += 1
            capability_id = str(payload.get("capability_id", "unknown"))
            by_capability[capability_id] = by_capability.get(capability_id, 0) + 1
    return count, by_capability


def detector_label(detector: DetectorSummary) -> str:
    if detector.status == "unknown":
        return "detector unknown"
    if detector.status == "bypass_detected":
        return "detector bypass {0}".format(detector.bypass_count)
    return "detector clear"


def observer_label(detector: DetectorSummary) -> str:
    if detector.status == "unknown":
        reason = detector.unknown_reason or ""
        return "observer unknown {0}".format(reason).strip()
    if detector.status == "bypass_detected":
        return "observer bypass {0}".format(detector.bypass_count)
    return "observer clear"


def observer_detail_label(detector: DetectorSummary) -> str:
    join = _counts_label(detector.join_reason_counts or {}, skip=("matched",))
    meta = _counts_label(detector.meta_reason_counts or {}, skip=())
    details = []
    if join:
        details.append("join {0}".format(join))
    if meta:
        details.append("meta {0}".format(meta))
    if not details:
        return "observer detail none"
    return "observer detail {0}".format("; ".join(details))


def soak_label(soak: SoakEvidence) -> str:
    if soak.status == "unknown":
        return "soak unknown"
    return "soak {0}h/{1}h {2}".format(
        soak.observed_hours,
        soak.required_hours,
        soak.status,
    )


def _payload(record: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
    try:
        parsed = json.loads(str(record.get("payload_json", "{}")))
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _created_at(record: Mapping[str, JsonValue]) -> datetime | None:
    created = str(record.get("created_at", ""))
    if not created:
        return None
    try:
        parsed = datetime.fromisoformat(created)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed


def _counts_label(counts: dict[str, int], *, skip: tuple[str, ...]) -> str:
    skipped = set(skip)
    parts = [
        "{0}={1}".format(key, value)
        for key, value in sorted(counts.items())
        if key not in skipped and value > 0
    ]
    return " ".join(parts)
