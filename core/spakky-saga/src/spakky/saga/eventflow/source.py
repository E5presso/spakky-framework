"""Stage 1: read the source tree into modules without importing any of it."""

import ast
from dataclasses import dataclass
from pathlib import Path

_SHARED_SERVICE = "(shared)"
_PACKAGE_FILE = "__init__"
_HIDDEN_PREFIX = "."
_SKIPPED_DIRECTORIES = frozenset(
    {"venv", "node_modules", "__pycache__", "build", "dist"}
)
"""Directories that hold installed or generated code, not the project's own."""


@dataclass(frozen=True, slots=True)
class SourceModule:
    """One parsed `*.py` file."""

    name: str
    """Dotted module name relative to the analyzed root; a package's `__init__` is the package."""
    package: str
    """Dotted name relative imports of this module start from."""
    service: str
    path: str
    """POSIX path relative to the analyzed root."""
    tree: ast.Module


def load_modules(root: Path, service: str | None) -> dict[str, SourceModule]:
    """Parse every `*.py` file under `root`, keyed by module name."""
    modules: dict[str, SourceModule] = {}
    for path in sorted(root.rglob("*.py")):
        relative = path.relative_to(root)
        if any(
            part.startswith(_HIDDEN_PREFIX) or part in _SKIPPED_DIRECTORIES
            for part in relative.parts[:-1]
        ):
            continue
        parts = relative.with_suffix("").parts
        is_package = parts[-1] == _PACKAGE_FILE
        name = ".".join(parts[:-1] if is_package else parts)
        package = name if is_package else ".".join(parts[:-1])
        modules[name] = SourceModule(
            name=name,
            package=package,
            service=service
            or (relative.parts[0] if len(relative.parts) > 1 else _SHARED_SERVICE),
            path=relative.as_posix(),
            tree=ast.parse(path.read_text(encoding="utf-8"), filename=str(path)),
        )
    return modules
