"""Tests for the CI helper that covers `extensions/`."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

import detect_ci_changes  # noqa: E402 - needs the scripts directory on sys.path


def test_extensions_changed_file_under_extensions_expect_true() -> None:
    """A change in the analyzer or the VS Code extension runs the extension jobs."""
    assert detect_ci_changes.extensions_changed(
        {"core/spakky/src/spakky/core/pod.py", "extensions/vscode/src/extension.ts"}
    )


def test_extensions_changed_ci_workflow_expect_true() -> None:
    """A change in the workflow that defines the extension jobs reruns them."""
    assert detect_ci_changes.extensions_changed({".github/workflows/ci.yml"})


def test_extensions_changed_files_the_catalog_test_does_not_read_expect_false() -> None:
    """Docs, tests, package manifests and the framework package skip the extension jobs."""
    assert not detect_ci_changes.extensions_changed(
        {
            "plugins/spakky-fastapi/README.md",
            "plugins/spakky-fastapi/pyproject.toml",
            "plugins/spakky-fastapi/tests/unit/test_main.py",
            "core/spakky/src/spakky/core/pod.py",
            "docs/guides/extensions.md",
            "uv.lock",
        }
    )


def test_extensions_changed_workspace_manifest_expect_true() -> None:
    """The catalog test reads the workspace members from the root pyproject.toml."""
    assert detect_ci_changes.extensions_changed({"pyproject.toml"})


def test_extensions_changed_plugin_source_expect_true() -> None:
    """The catalog test reads the settings classes in a plugin's source."""
    assert detect_ci_changes.extensions_changed(
        {"plugins/spakky-fastapi/src/spakky/plugins/fastapi/settings.py"}
    )


def test_extensions_changed_core_package_source_expect_true() -> None:
    """The catalog test reads the settings classes of the core packages it lists."""
    assert detect_ci_changes.extensions_changed(
        {"core/spakky-data/src/spakky/data/settings.py"}
    )


def test_extensions_changed_plugin_metadata_file_expect_true() -> None:
    """The catalog test compares the built-in plugin list with each package's metadata file."""
    assert detect_ci_changes.extensions_changed(
        {"plugins/spakky-fastapi/src/spakky/plugins/fastapi/spakky-plugin.toml"}
    )
    assert detect_ci_changes.extensions_changed(
        {"core/spakky-data/src/spakky/data/spakky-plugin.toml"}
    )


def test_extensions_changed_non_python_file_in_package_source_expect_false() -> None:
    """The catalog test reads only the Python files and the metadata file of a package's source."""
    assert not detect_ci_changes.extensions_changed(
        {"plugins/spakky-fastapi/src/spakky/plugins/fastapi/py.typed"}
    )
