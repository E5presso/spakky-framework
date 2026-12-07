"""What an editor is told about a line: where it leads and what is wrong with it."""

from dataclasses import dataclass
from enum import StrEnum

_SEPARATOR = ":"


class FindingSeverity(StrEnum):
    """How an editor marks a finding."""

    ERROR = "error"
    WARNING = "warning"
    INFORMATION = "information"


@dataclass(frozen=True, slots=True, order=True)
class Place:
    """A line of a file, relative to the analyzed root."""

    path: str
    line: int
    """1-based line number."""

    @classmethod
    def parse(cls, source: str) -> "Place":
        """Read the `path:line` form the model stores."""
        path, _, line = source.rpartition(_SEPARATOR)
        return cls(path, int(line))

    def to_dict(self) -> dict[str, object]:
        """Return the JSON form of this place."""
        return {"path": self.path, "line": self.line}


@dataclass(frozen=True, slots=True)
class Lens:
    """A line of text an editor shows above a place, leading to other places."""

    place: Place
    title: str
    targets: tuple[Place, ...]


@dataclass(frozen=True, slots=True)
class Finding:
    """A problem an editor marks on a line."""

    place: Place
    severity: FindingSeverity
    message: str
