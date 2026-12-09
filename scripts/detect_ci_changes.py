#!/usr/bin/env python3
"""Detect changed packages in the monorepo for CI matrix generation.

This script analyzes git changes and outputs a JSON list of package names
that need to be tested. It handles workspace member detection and
cascading changes (e.g., core changes trigger all package tests).

With ``--extensions`` it answers a different question: whether the jobs of
``extensions/`` (the ``spakky`` command line and the VS Code extension) have to
run. Those are not workspace packages, so they never appear in the package
list. The jobs run when a file under ``extensions/`` changed, and also when an
input of the command line's catalog test changed: that test compares the
built-in plugin list ``extensions/spakky-cli/plugins.json`` with the workspace
members in the root ``pyproject.toml``, and with the ``spakky-plugin.toml`` and
the settings classes in the sources of the packages under ``plugins/`` and
``core/``.

Usage:
    uv run python scripts/detect_ci_changes.py
    uv run python scripts/detect_ci_changes.py --base origin/main --head HEAD
    uv run python scripts/detect_ci_changes.py --base origin/main --extensions

Output:
    JSON array of package names: ["spakky", "spakky-fastapi"]
    With ``--extensions``: ``true`` or ``false``
"""

from __future__ import annotations

import json
import re
from typing import Annotated

import typer

from common import (
    ScriptError,
    err_console,
    get_all_packages,
    get_changed_files_between,
    get_changed_packages,
    print_error,
)
from lib.git import ROOT_FILES_TRIGGER_ALL

app = typer.Typer(
    help="Detect changed packages for CI matrix generation.",
    no_args_is_help=False,
)


CORE_PACKAGE_NAME = "spakky"
"""Name of the core package that triggers full test runs when changed."""

EXTENSIONS_DIRECTORY = "extensions/"
"""Directory of the developer tools that are built and tested outside the uv workspace."""

EXTENSIONS_WORKFLOW = ".github/workflows/ci.yml"
"""Workflow that defines the extension jobs; changing it reruns them."""

WORKSPACE_MANIFEST = "pyproject.toml"
"""Root manifest; the catalog test reads the workspace members from it."""

CATALOG_SOURCE_PATTERN = re.compile(
    r"^(plugins|core)/(?P<package>[^/]+)/src/(.+\.py|(.+/)?spakky-plugin\.toml)$"
)
"""Files of a package the catalog test reads: its Python sources and its metadata file."""


def extensions_changed(changed_files: set[str]) -> bool:
    """Tell whether the extension jobs have to run for these changed files.

    Args:
        changed_files: Paths relative to the repository root.

    Returns:
        True if a file under ``extensions/``, the CI workflow itself or an
        input of the catalog test changed.
    """
    return any(
        path.startswith(EXTENSIONS_DIRECTORY)
        or path == EXTENSIONS_WORKFLOW
        or catalog_input_changed(path)
        for path in changed_files
    )


def catalog_input_changed(path: str) -> bool:
    """Tell whether ``extensions/spakky-cli/tests/catalog.rs`` reads this file.

    The test reads the root ``pyproject.toml``, and every Python source and
    the ``spakky-plugin.toml`` of the packages in the plugin list: all of
    ``plugins/`` and all of ``core/`` but the framework package itself.

    Args:
        path: Path relative to the repository root.

    Returns:
        True if the catalog test reads the file.
    """
    if path == WORKSPACE_MANIFEST:
        return True
    matched = CATALOG_SOURCE_PATTERN.match(path)
    return matched is not None and matched.group("package") != CORE_PACKAGE_NAME


@app.command()
def main(
    base_ref: Annotated[
        str,
        typer.Option("--base", "-b", help="Base git reference for comparison."),
    ] = "origin/main",
    head_ref: Annotated[
        str,
        typer.Option("--head", "-h", help="Head git reference for comparison."),
    ] = "HEAD",
    verbose: Annotated[
        bool,
        typer.Option("--verbose", "-v", help="Show detailed output to stderr."),
    ] = False,
    extensions: Annotated[
        bool,
        typer.Option(
            "--extensions",
            help="Print true or false: whether the jobs of extensions/ have to run.",
        ),
    ] = False,
) -> None:
    """Detect changed packages and output JSON list for CI matrix."""
    try:
        if extensions:
            print(
                json.dumps(
                    extensions_changed(get_changed_files_between(base_ref, head_ref))
                )
            )
            return

        packages = get_all_packages()
        if not packages:
            print_error("No workspace packages found.")
            raise typer.Exit(1)

        all_package_names = {pkg.name for pkg in packages}
        changed_files = get_changed_files_between(base_ref, head_ref)

        if verbose:
            err_console.print(f"[dim]Comparing {base_ref}...{head_ref}[/]")
            err_console.print(f"[dim]Found {len(changed_files)} changed files[/]")

        changed_packages = get_changed_packages(changed_files)
        changed_package_names = {pkg.name for pkg in changed_packages}

        # If core framework changes, test everything
        if CORE_PACKAGE_NAME in changed_package_names:
            if verbose:
                err_console.print(
                    f"[yellow]Core package '{CORE_PACKAGE_NAME}' changed, "
                    "testing all packages[/]"
                )
            changed_package_names = all_package_names

        # If root config files change, test everything
        if changed_files & ROOT_FILES_TRIGGER_ALL:
            if verbose:
                err_console.print(
                    "[yellow]Root config files changed, testing all packages[/]"
                )
            changed_package_names = all_package_names

        # Output JSON for GitHub Actions matrix (use print, not console.print
        # to avoid Rich wrapping long lines which breaks GitHub Actions output)
        result = sorted(changed_package_names)
        print(json.dumps(result))

        if verbose:
            err_console.print(f"[dim]Output: {len(result)} packages[/]")

    except ScriptError as e:
        print_error(str(e))
        raise typer.Exit(1) from e


if __name__ == "__main__":
    app()
