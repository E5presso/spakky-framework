"""Result of the static event-flow analysis."""

from dataclasses import dataclass
from enum import StrEnum

SCHEMA_VERSION = 4


class EventKind(StrEnum):
    """How an event travels."""

    DOMAIN = "domain"
    """Stays in the process that raised it."""
    INTEGRATION = "integration"
    """Leaves through the event bus: a broker directly, or the outbox first."""
    UNKNOWN = "unknown"
    """Derives from `AbstractEvent` only, or is declared outside the analyzed code."""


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
    EVENT_CYCLE = "event_cycle"
    """Handlers whose events lead back to the first one, so the flow never ends."""


@dataclass(frozen=True, slots=True, kw_only=True)
class EventInfo:
    """An event class the flow mentions."""

    name: str
    kind: EventKind
    service: str | None
    """Service that declares the class; None when it is declared outside the analyzed code."""
    source: str | None
    """`path:line` of the class."""

    def to_dict(self) -> dict[str, object]:
        """Return the JSON form of this event."""
        return {
            "name": self.name,
            "kind": self.kind.value,
            "service": self.service,
            "source": self.source,
        }


@dataclass(frozen=True, slots=True, kw_only=True)
class Emission:
    """One call that puts an event on its way."""

    event: str
    via: str
    """Method the event was handed to: `add_event`, `send`, or `publish`."""
    source: str
    """`path:line` of the call."""

    def to_dict(self) -> dict[str, object]:
        """Return the JSON form of this emission."""
        return {"event": self.event, "via": self.via, "source": self.source}


@dataclass(frozen=True, slots=True, kw_only=True)
class FlowNode:
    """One starting method and the events its code can emit."""

    kind: FlowNodeKind
    service: str
    name: str
    """`Class.method` of the handler or use case."""
    event: str | None
    """Event the method receives; None for an entry use case."""
    emissions: tuple[Emission, ...]
    source: str
    """`path:line` of the method, relative to the analyzed root."""

    @property
    def emits(self) -> tuple[str, ...]:
        """Names of the emitted events, sorted, each once."""
        return tuple(sorted({emission.event for emission in self.emissions}))

    def to_dict(self) -> dict[str, object]:
        """Return the JSON form of this node."""
        return {
            "kind": self.kind.value,
            "service": self.service,
            "name": self.name,
            "event": self.event,
            "emits": list(self.emits),
            "emissions": [emission.to_dict() for emission in self.emissions],
            "source": self.source,
        }


@dataclass(frozen=True, slots=True, kw_only=True)
class FlowIssue:
    """One finding of the analysis."""

    kind: FlowIssueKind
    subject: str
    """Event name, `path:line` for an unresolved emission, or `A -> B -> A` for a cycle."""

    def to_dict(self) -> dict[str, object]:
        """Return the JSON form of this issue."""
        return {"kind": self.kind.value, "subject": self.subject}


@dataclass(frozen=True, slots=True, kw_only=True)
class RollbackStep:
    """One step back along the chain of events that led to a failure."""

    event: str
    """Event whose fault is published at this step."""
    handlers: tuple[FlowNode, ...]
    """`@on_fault` handlers that undo the work behind `event`; empty when nothing undoes it."""

    def to_dict(self) -> dict[str, object]:
        """Return the JSON form of this step."""
        return {
            "event": self.event,
            "handlers": [
                {"service": handler.service, "name": handler.name}
                for handler in self.handlers
            ],
        }


@dataclass(frozen=True, slots=True, kw_only=True)
class EventFlowModel:
    """Event flow of the analyzed services."""

    events: tuple[EventInfo, ...]
    nodes: tuple[FlowNode, ...]
    issues: tuple[FlowIssue, ...]

    def to_dict(self) -> dict[str, object]:
        """Return the JSON form of this model."""
        return {
            "schema_version": SCHEMA_VERSION,
            "events": [event.to_dict() for event in self.events],
            "nodes": [node.to_dict() for node in self.nodes],
            "issues": [issue.to_dict() for issue in self.issues],
            "cycles": [
                [
                    {
                        "service": node.service,
                        "name": node.name,
                        "receives": node.event,
                        "source": node.source,
                    }
                    for node in cycle
                ]
                for cycle in self.cycles()
            ],
            "rollbacks": [
                {
                    "service": node.service,
                    "name": node.name,
                    "event": node.event,
                    "steps": [step.to_dict() for step in self.rollback(node)],
                }
                for node in self.nodes
                if node.kind is FlowNodeKind.ON_EVENT
            ],
        }

    def cycles(self) -> tuple[tuple[FlowNode, ...], ...]:
        """Return every loop of `@on_event` handlers, each starting at its first node.

        A loop is a run of handlers in which each one emits the event the next
        one receives and the last one emits the event the first one receives.
        """
        handlers = [node for node in self.nodes if node.kind is FlowNodeKind.ON_EVENT]
        found: list[tuple[FlowNode, ...]] = []

        def walk(path: tuple[int, ...]) -> None:
            for index, following in enumerate(handlers):
                if following.event not in handlers[path[-1]].emits:
                    continue
                if index == path[0]:
                    found.append(tuple(handlers[step] for step in path))
                elif index > path[0] and index not in path:
                    walk((*path, index))

        for start in range(len(handlers)):
            walk((start,))
        return tuple(found)

    def rollback(self, failing: FlowNode) -> tuple[RollbackStep, ...]:
        """Return what is undone, in order, when `failing` cannot handle its event.

        The fault of the event it received comes first. That event was emitted
        by a handler of an earlier event, whose fault comes next, and so on back
        to the event that started the flow.
        """
        steps: list[RollbackStep] = []
        pending = [failing.event] if failing.event is not None else []
        seen: set[str] = set()
        while pending:
            event = pending.pop(0)
            if event in seen:
                continue
            seen.add(event)
            steps.append(
                RollbackStep(
                    event=event,
                    handlers=tuple(
                        node
                        for node in self.nodes
                        if node.kind is FlowNodeKind.ON_FAULT and node.event == event
                    ),
                )
            )
            pending += [
                node.event
                for node in self.nodes
                if node.kind is FlowNodeKind.ON_EVENT
                and event in node.emits
                and node.event is not None
            ]
        return tuple(steps)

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
