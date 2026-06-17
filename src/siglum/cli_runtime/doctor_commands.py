from __future__ import annotations

from pathlib import Path

import typer

from .context import echo_json, state_for_home


def register_doctor_commands(app: typer.Typer) -> None:
    @app.command("doctor", help="Diagnose local Siglum setup and print repair guidance.")
    def doctor(home: Path | None = typer.Option(None, "--home")) -> None:
        from siglum.doctor_runtime import doctor_report

        echo_json(doctor_report(state_for_home(home).root.parent))
