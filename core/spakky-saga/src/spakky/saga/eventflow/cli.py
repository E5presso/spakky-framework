"""`spakky-eventflow` command: analyze service code and print or draw its event flow."""

from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer

from spakky.saga.eventflow.analyzer import analyze
from spakky.saga.eventflow.error import EventFlowSourceNotFoundError
from spakky.saga.eventflow.model import EventFlowModel, FlowIssueKind
from spakky.saga.eventflow.render import (
    render_html,
    render_json,
    render_mermaid,
    render_text,
)

app = typer.Typer(add_completion=False, no_args_is_help=True)

_EXIT_ISSUES = 1
_EXIT_USAGE = 2
_STRICT_FAILURES = (FlowIssueKind.UNRESOLVED_EMISSION, FlowIssueKind.EVENT_CYCLE)


class OutputFormat(StrEnum):
    """Output of the `analyze` command."""

    TEXT = "text"
    JSON = "json"
    MERMAID = "mermaid"
    HTML = "html"


_RENDERERS = {
    OutputFormat.TEXT: render_text,
    OutputFormat.JSON: render_json,
    OutputFormat.MERMAID: render_mermaid,
    OutputFormat.HTML: render_html,
}


def _unresolved(model: EventFlowModel) -> int:
    return sum(1 for issue in model.issues if issue.kind in _STRICT_FAILURES)


@app.command(name="analyze")
def analyze_command(
    root: Annotated[
        Path,
        typer.Argument(help="Directory of the service sources to read."),
    ],
    output_format: Annotated[
        OutputFormat,
        typer.Option("--format", "-f", help="Output format."),
    ] = OutputFormat.TEXT,
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="File to write instead of stdout."),
    ] = None,
    service: Annotated[
        str | None,
        typer.Option(help="Service name for every file, for a one-service repository."),
    ] = None,
    strict: Annotated[
        bool,
        typer.Option(
            help="Exit 1 on an unreadable publish call or on events that loop."
        ),
    ] = False,
) -> None:
    """Find which handler receives which event and which events it emits."""
    try:
        model = analyze(root, service=service)
    except EventFlowSourceNotFoundError as error:
        typer.echo(f"{error.message}: {root}", err=True)
        raise typer.Exit(_EXIT_USAGE) from error
    rendered = _RENDERERS[output_format](model)
    if output is None:
        typer.echo(rendered)
    else:
        output.write_text(rendered, encoding="utf-8")
        typer.echo(f"wrote {output}", err=True)
    if strict and _unresolved(model) > 0:
        raise typer.Exit(_EXIT_ISSUES)


@app.callback()
def main_callback() -> None:
    """Static event-flow tools of spakky-saga."""


def main() -> None:
    """Console-script entry point."""
    app()
