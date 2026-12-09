#!/usr/bin/env python3
"""Build the plugin list the `spakky` command line is compiled with.

Every `plugins/*` and `core/*` member of the workspace, except the framework
package itself, describes itself in a `spakky-plugin.toml` next to the module
its `spakky.plugins` entry point names. This script reads those files and the
settings classes of each package and writes the list to
`extensions/spakky-cli/plugins.json`. The file is committed, because the
command line is built from its own directory alone; CI runs this script with
`--check` and fails when the committed file is not what the packages say.

Usage:
    uv run python scripts/build_plugin_catalog.py
    uv run python scripts/build_plugin_catalog.py --check
    uv run python scripts/build_plugin_catalog.py --output plugins.json
"""

from __future__ import annotations

import json
import tomllib
from pathlib import Path
from typing import Annotated

import typer

from lib.config import WORKSPACE_ROOT
from lib.console import print_error, print_success
from lib.errors import ScriptError
from lib.plugin_catalog import (
    ENTRY_POINT_GROUP,
    METADATA_FILE,
    OFFICIAL,
    CatalogError,
    catalog_document,
    metadata_path,
    package_entry,
    settings_variables,
)
from lib.workspace import get_workspace_members

app = typer.Typer(help="Build the built-in plugin list of the spakky command line.")

BUILT_IN_LIST = Path("extensions/spakky-cli/plugins.json")
"""The committed list, relative to the repository root."""

FRAMEWORK_MEMBER = "core/spakky"
"""The framework package: every project has it, so it is not in the list."""

LISTED_DIRECTORIES = ("plugins/", "core/")
"""Workspace members under these directories are in the list."""

SOURCE_DIRECTORY = "src"
MANIFEST = "pyproject.toml"


def listed_members(members: list[str]) -> list[str]:
    """Return the workspace members that belong in the list.

    Args:
        members: Member paths of the root `pyproject.toml`.
    """
    return sorted(
        member
        for member in members
        if member.startswith(LISTED_DIRECTORIES) and member != FRAMEWORK_MEMBER
    )


def member_entry(root: Path, member: str) -> dict[str, object]:
    """Return the entry of one workspace member.

    Args:
        root: Repository root.
        member: Member path (`plugins/spakky-redis`).

    Raises:
        CatalogError: If the member has no entry point, no metadata file next
            to its entry point module, or a metadata file that cannot be used.
    """
    directory = root / member
    with open(directory / MANIFEST, "rb") as file:
        project = tomllib.load(file).get("project", {})
    modules = [
        str(target).split(":", 1)[0]
        for target in project.get("entry-points", {})
        .get(ENTRY_POINT_GROUP, {})
        .values()
    ]
    if not modules:
        raise CatalogError(f"{member}: no `{ENTRY_POINT_GROUP}` entry point")
    source = directory / SOURCE_DIRECTORY
    candidates = [source / metadata_path(module) for module in modules]
    metadata = next((path for path in candidates if path.is_file()), None)
    if metadata is None:
        raise CatalogError(
            f"{member}: no {METADATA_FILE} at {candidates[0].relative_to(root)}"
        )
    sources = [
        path.read_text(encoding="utf-8") for path in sorted(source.rglob("*.py"))
    ]
    return package_entry(
        str(project.get("name", "")),
        OFFICIAL,
        metadata.read_text(encoding="utf-8"),
        settings_variables(sources),
    )


def build(root: Path, members: list[str]) -> str:
    """Return the text of the list for these workspace members.

    Args:
        root: Repository root.
        members: Member paths of the root `pyproject.toml`.
    """
    entries = [member_entry(root, member) for member in listed_members(members)]
    return json.dumps(catalog_document(entries), ensure_ascii=False, indent=2) + "\n"


@app.command()
def main(
    check: Annotated[
        bool,
        typer.Option(
            "--check", help="Write nothing; fail when the file is out of date."
        ),
    ] = False,
    output: Annotated[
        Path | None,
        typer.Option(
            "--output", "-o", help="File to write instead of the built-in list."
        ),
    ] = None,
) -> None:
    """Write the plugin list, or check that the committed one is up to date."""
    target = output if output is not None else WORKSPACE_ROOT / BUILT_IN_LIST
    try:
        text = build(WORKSPACE_ROOT, get_workspace_members())
    except ScriptError as error:
        print_error(str(error))
        raise typer.Exit(1) from error
    if not check:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        print_success(f"Wrote {target}")
        return
    if not target.is_file() or target.read_text(encoding="utf-8") != text:
        print_error(
            f"{target} is out of date. Run `uv run python scripts/build_plugin_catalog.py`."
        )
        raise typer.Exit(1)
    print_success(f"{target} is up to date")


if __name__ == "__main__":
    app()
