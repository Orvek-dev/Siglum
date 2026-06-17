from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Mapping
from urllib.parse import quote

from pydantic import JsonValue

from siglum.trust_loop_runtime import FlightRecorder, SQLiteControlPlaneStore

_KV_TRIPWIRE_SNAPSHOT: Final = "self_protection.tripwire.snapshot.v1"
_MISSING: Final = "<missing>"
_UNSAFE_SYMLINK_ESCAPE: Final = "<unsafe-symlink-escape>"


@dataclass(frozen=True, slots=True)
class TripwireChange:
    path: str
    before: str
    after: str

    def to_payload(self) -> dict[str, JsonValue]:
        return {"path": self.path, "before": self.before, "after": self.after}


def snapshot_tripwire(store: SQLiteControlPlaneStore, paths: tuple[Path, ...]) -> int:
    snapshot = _snapshot(paths)
    store.kv_set(_KV_TRIPWIRE_SNAPSHOT, json.dumps(snapshot, sort_keys=True))
    return len(snapshot)


def check_tripwire(
    store: SQLiteControlPlaneStore,
    recorder: FlightRecorder,
    paths: tuple[Path, ...],
) -> tuple[TripwireChange, ...]:
    before = _load_snapshot(store)
    changes = diff_tripwire_snapshot(before, paths)
    record_tripwire_changes(recorder, changes)
    return changes


def load_tripwire_snapshot_readonly(state_path: Path) -> dict[str, str]:
    if not state_path.exists():
        return {}
    uri = "file:{0}?mode=ro".format(quote(state_path.as_posix(), safe="/:"))
    try:
        with sqlite3.connect(uri, uri=True) as connection:
            row = connection.execute(
                "SELECT value FROM kv WHERE name = ?",
                (_KV_TRIPWIRE_SNAPSHOT,),
            ).fetchone()
    except sqlite3.Error:
        return {}
    return _decode_snapshot(row[0] if row is not None else None)


def diff_tripwire_snapshot(
    before: Mapping[str, str],
    paths: tuple[Path, ...],
) -> tuple[TripwireChange, ...]:
    after = _snapshot(paths)
    return tuple(
        TripwireChange(path=path, before=before.get(path, _MISSING), after=after[path])
        for path in sorted(after)
        if before.get(path, _MISSING) != after[path]
    )


def record_tripwire_changes(
    recorder: FlightRecorder,
    changes: tuple[TripwireChange, ...],
) -> None:
    if changes:
        recorder.ledger.append(
            kind="tripwire",
            run_id="self_protection.tripwire",
            payload={"changed": [change.to_payload() for change in changes]},
        )


def _load_snapshot(store: SQLiteControlPlaneStore) -> dict[str, str]:
    raw = store.kv_get(_KV_TRIPWIRE_SNAPSHOT)
    return _decode_snapshot(raw)


def _decode_snapshot(raw: str | None) -> dict[str, str]:
    if raw is None:
        return {}
    try:
        decoded = json.loads(str(raw))
    except ValueError:
        return {}
    if not isinstance(decoded, dict):
        return {}
    return {str(key): str(value) for key, value in decoded.items()}


def _snapshot(paths: tuple[Path, ...]) -> dict[str, str]:
    return {_path_key(path): _file_digest(path) for path in paths}


def _path_key(path: Path) -> str:
    expanded = path.expanduser()
    if expanded.is_absolute():
        return expanded.as_posix()
    return (Path.cwd() / expanded).as_posix()


def _file_digest(path: Path) -> str:
    if not path.exists():
        return _MISSING
    if path.is_symlink() and not _resolved_inside_parent(path):
        return _UNSAFE_SYMLINK_ESCAPE
    if path.is_dir():
        return "<dir>"
    if path.name == "state.sqlite3":
        return _sqlite_state_digest(path)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _sqlite_state_digest(path: Path) -> str:
    try:
        canonical = _sqlite_state_payload(path)
    except sqlite3.Error:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _sqlite_state_payload(path: Path) -> str:
    uri = "file:{0}?mode=ro".format(quote(path.as_posix(), safe="/:"))
    payload: dict[str, list[list[str]]] = {}
    with sqlite3.connect(uri, uri=True) as connection:
        table_rows = connection.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
            "ORDER BY name",
        ).fetchall()
        for row in table_rows:
            table = str(row[0])
            columns = _table_columns(connection, table)
            if not columns:
                continue
            payload[table] = _table_rows(connection, table, columns)
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def _table_columns(connection: sqlite3.Connection, table: str) -> list[str]:
    rows = connection.execute("PRAGMA table_info({0})".format(_quote_identifier(table))).fetchall()
    return [str(row[1]) for row in rows]


def _table_rows(
    connection: sqlite3.Connection,
    table: str,
    columns: list[str],
) -> list[list[str]]:
    quoted_columns = ", ".join(_quote_identifier(column) for column in columns)
    query = "SELECT {0} FROM {1}".format(quoted_columns, _quote_identifier(table))
    params: tuple[str, ...] = ()
    if table == "kv" and "name" in columns:
        query += " WHERE name != ?"
        params = (_KV_TRIPWIRE_SNAPSHOT,)
    query += " ORDER BY {0}".format(quoted_columns)
    return [[str(value) for value in row] for row in connection.execute(query, params).fetchall()]


def _quote_identifier(value: str) -> str:
    return '"{0}"'.format(value.replace('"', '""'))


def _resolved_inside_parent(path: Path) -> bool:
    parent = path.parent.expanduser().resolve(strict=False)
    try:
        resolved = path.resolve(strict=True)
    except OSError:
        return False
    try:
        resolved.relative_to(parent)
    except ValueError:
        return False
    return True
