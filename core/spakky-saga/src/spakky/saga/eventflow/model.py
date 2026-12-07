"""Result of the static event-flow analysis."""

from enum import StrEnum

from spakky.core.common.mutability import immutable


class FlowNodeKind(StrEnum):
    """Why a method is a starting point of the analysis."""

    ON_EVENT = "on_event"
    """Handler method that receives an event."""
    ON_FAULT = "on_fault"
    """Handler method that receives the fault of an event and undoes work."""
    ENTRY = "entry"
    """Use case that emits events without being reached from a handler."""


class FlowIssueKind(StrEnum):
    """Finding the analysis reports beside the flow itself."""

    UNRESOLVED_EMISSION = "unresolved_emission"
    """A publish call whose event type could not be read from the code."""
    NO_SUBSCRIBER = "no_subscriber"
    """An emitted event no handler in the analyzed code receives."""
    NO_FAULT_HANDLER = "no_fault_handler"
    """An event with a receiver but no `@on_fault` handler for its failure."""


@immutable
class FlowNode:
    """One starting method and the events its code can emit."""

    kind: FlowNodeKind
    service: str
    name: str
    """`Class.method` of the handler or use case."""
    event: str | None
    """Event the method receives; None for an entry use case."""
    emits: tuple[str, ...]
    source: str
    """`path:line` of the method, relative to the analyzed root."""

    def to_dict(self) -> dict[str, object]:
        """Return the JSON form of this node."""
        return {
            "kind": self.kind.value,
            "service": self.service,
            "name": self.name,
            "event": self.event,
            "emits": list(self.emits),
            "source": self.source,
        }


@immutable
class FlowIssue:
    """One finding of the analysis."""

    kind: FlowIssueKind
    subject: str
    """Event name, or `path:line` for an unresolved emission."""

    def to_dict(self) -> dict[str, object]:
        """Return the JSON form of this issue."""
        return {"kind": self.kind.value, "subject": self.subject}


@immutable
class EventFlowModel:
    """Event flow of the analyzed services."""

    nodes: tuple[FlowNode, ...]
    issues: tuple[FlowIssue, ...]

    def to_dict(self) -> dict[str, object]:
        """Return the JSON form of this model."""
        return {
            "nodes": [node.to_dict() for node in self.nodes],
            "issues": [issue.to_dict() for issue in self.issues],
        }

    def receivers(self, event: str) -> tuple[FlowNode, ...]:
        """Return the `@on_event` handlers of `event`."""
        return tuple(
            node
            for node in self.nodes
            if node.kind is FlowNodeKind.ON_EVENT and node.event == event
        )

    def roots(self) -> tuple[str, ...]:
        """Return received events that no analyzed handler emits, sorted by name."""
        emitted = {
            event
            for node in self.nodes
            if node.kind is not FlowNodeKind.ENTRY
            for event in node.emits
        }
        received = {
            node.event
            for node in self.nodes
            if node.kind is FlowNodeKind.ON_EVENT and node.event is not None
        }
        return tuple(sorted(received - emitted))
