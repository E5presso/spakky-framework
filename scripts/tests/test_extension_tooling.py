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


def test_extensions_changed_python_packages_only_expect_false() -> None:
    """A change that touches only Python packages and docs skips the extension jobs."""
    assert not detect_ci_changes.extensions_changed(
        {"plugins/spakky-fastapi/README.md", "docs/guides/extensions.md", "uv.lock"}
    )
