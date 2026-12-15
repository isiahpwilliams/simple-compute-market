"""The ``arkhai-inference`` command."""

from __future__ import annotations

from importlib.metadata import version
from typing import Annotated

import typer

DISTRIBUTION = "arkhai-inference-seller"

app = typer.Typer(
    name="arkhai-inference",
    help="Generate an inference seller's Compose stack from one document, and check that it is selling.",
    no_args_is_help=True,
    pretty_exceptions_enable=False,
)


def _print_version(requested: bool) -> None:
    if requested:
        typer.echo(f"arkhai-inference {version(DISTRIBUTION)}")
        raise typer.Exit


@app.callback()
def main(
    _version: Annotated[
        bool,
        typer.Option("--version", callback=_print_version, is_eager=True, help="Print the tool's version and exit."),
    ] = False,
) -> None:
    """Generate an inference seller's Compose stack from one document, and check that it is selling."""
