"""Tests for the release and CI helpers that cover `extensions/`."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))

import bump_packages  # noqa: E402 - needs the scripts directory on sys.path
import detect_ci_changes  # noqa: E402 - needs the scripts directory on sys.path

CARGO_LOCK = """[[package]]
name = "serde"
version = "1.0.0"

[[package]]
name = "spakky-analyzer"
version = "1.0.0"
dependencies = [
 "serde",
]
"""

PACKAGE_LOCK = """{
  "name": "spakky",
  "version": "1.0.0",
  "packages": {
    "": {
      "name": "spakky",
      "version": "1.0.0"
    },
    "node_modules/semver": {
      "version": "1.0.0"
    }
  }
}
"""

ROOT_CHANGELOG = """## v2.0.0 (2026-01-02)

### Feat

- **extensions**: 분석기가 Pod 순환을 찾습니다
- **saga**: 보상 순서를 바꿉니다

### Fix

- **llm**: 스키마 검증을 고칩니다

## v1.1.0 (2026-01-01)

### Feat

- **fastapi**: SSE를 지원합니다

## v1.0.1 (2025-12-31)

### Fix

- **extensions**: 확장이 서버를 다시 띄웁니다
"""


def _extension_tree(root: Path) -> None:
    (root / bump_packages.ANALYZER_CARGO_LOCK).parent.mkdir(parents=True)
    (root / bump_packages.VSCODE_PACKAGE_LOCK).parent.mkdir(parents=True)
    (root / bump_packages.ANALYZER_CARGO_LOCK).write_text(CARGO_LOCK)
    (root / bump_packages.VSCODE_PACKAGE_LOCK).write_text(PACKAGE_LOCK)


def test_sync_extension_lock_files_same_version_dependency_expect_only_own_entries_bumped(
    tmp_path: Path,
) -> None:
    """A dependency at the same version keeps its version; only the extension's entries change."""
    _extension_tree(tmp_path)

    bump_packages.sync_extension_lock_files("1.1.0", tmp_path)

    cargo_lock = (tmp_path / bump_packages.ANALYZER_CARGO_LOCK).read_text()
    assert 'name = "spakky-analyzer"\nversion = "1.1.0"' in cargo_lock
    assert 'name = "serde"\nversion = "1.0.0"' in cargo_lock
    package_lock = (tmp_path / bump_packages.VSCODE_PACKAGE_LOCK).read_text()
    assert package_lock.count('"version": "1.1.0"') == 2
    assert '"node_modules/semver": {\n      "version": "1.0.0"' in package_lock


def test_sync_extension_lock_files_missing_entry_expect_pattern_not_found(
    tmp_path: Path,
) -> None:
    """A lock file without the extension's entry stops the release instead of passing silently."""
    _extension_tree(tmp_path)
    (tmp_path / bump_packages.ANALYZER_CARGO_LOCK).write_text(
        '[[package]]\nname = "serde"\nversion = "1.0.0"\n'
    )

    with pytest.raises(bump_packages.PatternNotFoundError):
        bump_packages.sync_extension_lock_files("1.1.0", tmp_path)


def test_extract_extension_changelog_mixed_scopes_expect_only_extension_entries() -> (
    None
):
    """Only `extensions` entries stay, under the versions and groups that have one."""
    changelog = bump_packages.extract_extension_changelog(ROOT_CHANGELOG)

    assert changelog.startswith(bump_packages.EXTENSION_CHANGELOG_HEADER)
    body = changelog[len(bump_packages.EXTENSION_CHANGELOG_HEADER) :]
    assert body == (
        "\n## v2.0.0 (2026-01-02)\n"
        "\n### Feat\n\n"
        "- 분석기가 Pod 순환을 찾습니다\n"
        "\n## v1.0.1 (2025-12-31)\n"
        "\n### Fix\n\n"
        "- 확장이 서버를 다시 띄웁니다\n"
    )


def test_extract_extension_changelog_no_extension_entry_expect_header_only() -> None:
    """A root changelog without an `extensions` entry gives the header alone."""
    changelog = bump_packages.extract_extension_changelog(
        "## v1.1.0 (2026-01-01)\n\n### Feat\n\n- **fastapi**: SSE를 지원합니다\n"
    )

    assert changelog == bump_packages.EXTENSION_CHANGELOG_HEADER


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
