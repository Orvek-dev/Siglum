from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path

import typer
from pydantic import JsonValue

from .context import echo_json, state_for_home


def register_observe_commands(app: typer.Typer) -> None:
    @app.command("observe", help="Import independent host observations and compare them to Siglum.")
    def observe(
        event_json: str | None = typer.Option(None, "--event-json"),
        import_jsonl: Path | None = typer.Option(None, "--import-jsonl"),
        report: bool = typer.Option(False, "--report"),
        sample_pid: int | None = typer.Option(None, "--sample-pid"),
        sample_tree: bool = typer.Option(False, "--sample-tree"),
        sample_until_exit: bool = typer.Option(False, "--sample-until-exit"),
        sample_seconds: float = typer.Option(0.0, "--sample-seconds"),
        sample_interval: float = typer.Option(1.0, "--sample-interval"),
        jsonl_out: Path | None = typer.Option(None, "--jsonl-out"),
        host: str = typer.Option("unknown", "--host"),
        run_id: str = typer.Option("run.observe", "--run-id"),
        session_id: str | None = typer.Option(None, "--session-id"),
        source: str = typer.Option("siglum-independent-observer", "--source"),
        home: Path | None = typer.Option(None, "--home"),
    ) -> None:
        from siglum.independent_observer_runtime import (
            IndependentObservation,
            compare_independent_observations,
            record_independent_observation,
        )
        from siglum.trust_loop_runtime import SQLiteEvidenceLedger

        state = state_for_home(home)
        ledger = SQLiteEvidenceLedger(state.ledger_path)
        if report:
            echo_json(compare_independent_observations(tuple(ledger.records())).to_payload())
            return
        if sample_pid is not None:
            from siglum.independent_observer_runtime.sampler import (
                ObservedProcessContext,
                collect_process_observations,
                collect_process_tree_observations,
                observations_to_jsonl,
            )

            deadline = time.monotonic() + max(0.0, sample_seconds)
            rows: list[str] = []
            collector = collect_process_tree_observations if sample_tree else collect_process_observations
            while True:
                observed_at = datetime.now(UTC).isoformat()
                observations = collector(
                    ObservedProcessContext(
                        pid=sample_pid,
                        host=host,
                        run_id=run_id,
                        session_id=session_id,
                        observed_at=observed_at,
                        source=source,
                    )
                )
                if sample_until_exit and not observations:
                    break
                rows.append(
                    observations_to_jsonl(observations)
                )
                if sample_seconds <= 0 or time.monotonic() >= deadline:
                    break
                time.sleep(max(0.1, sample_interval))
            output = "".join(rows)
            if jsonl_out is not None:
                jsonl_out.write_text(output, encoding="utf-8")
                echo_json({"written": str(jsonl_out), "bytes": len(output.encode("utf-8"))})
            else:
                typer.echo(output, nl=False)
            return
        if event_json is not None:
            observation = IndependentObservation.model_validate(_json_object(event_json))
            event = record_independent_observation(ledger, observation)
            echo_json({"record_id": event.record_id, "event_id": observation.event_id})
            return
        if import_jsonl is not None:
            count = 0
            for line in import_jsonl.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                observation = IndependentObservation.model_validate(_json_object(line))
                record_independent_observation(ledger, observation)
                count += 1
            echo_json({"imported": count})
            return
        raise typer.BadParameter("provide --event-json, --import-jsonl, or --report")


def _json_object(raw: str) -> dict[str, JsonValue]:
    try:
        parsed: JsonValue = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise typer.BadParameter("invalid json") from exc
    if not isinstance(parsed, dict):
        raise typer.BadParameter("json must be an object")
    return {str(key): value for key, value in parsed.items()}
