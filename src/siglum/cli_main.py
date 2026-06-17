from __future__ import annotations

import typer

from siglum.cli_runtime import register_product_commands

app = typer.Typer(
    no_args_is_help=True,
    help=(
        "Siglum - a local-first governance control plane for AI agents. "
        "Agent platforms plug in through gates; Siglum decides, records, and "
        "earns autonomy down to fewer asks."
    ),
)


def _version_callback(value: bool) -> None:
    if value:
        from siglum import __version__

        typer.echo("siglum {0}".format(__version__))
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(
        False,
        "--version",
        callback=_version_callback,
        is_eager=True,
        help="Show the installed siglum version and exit.",
    ),
) -> None:
    return None


register_product_commands(app)
