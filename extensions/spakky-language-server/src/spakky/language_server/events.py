"""Turns an event-flow model into what an editor shows at a file and line."""

from spakky.saga.eventflow.model import (
    EventFlowModel,
    FlowIssueKind,
    FlowNode,
    FlowNodeKind,
)

from spakky.language_server.places import Finding, FindingSeverity, Lens, Place


class FlowIndex:
    """Answers editor questions about one analyzed event flow."""

    _model: EventFlowModel

    def __init__(self, model: EventFlowModel) -> None:
        self._model = model

    def targets(self, path: str, line: int) -> tuple[Place, ...]:
        """Return where the event at this line goes to or comes from.

        On a publish call: the handlers that receive the event. On a handler:
        the publish calls that emit the event it receives.
        """
        here = Place(path, line)
        found: set[Place] = set()
        for node in self._model.nodes:
            for emission in node.emissions:
                if Place.parse(emission.source) == here:
                    found.update(self._receivers(emission.event))
            if Place.parse(node.source) == here and node.event is not None:
                found.update(self._emitted_at(node.event))
        return tuple(sorted(found))

    def lenses(self, path: str) -> tuple[Lens, ...]:
        """Return the lines of text to show above the handlers and publish calls of a file."""
        found: list[Lens] = []
        for node in self._model.nodes:
            place = Place.parse(node.source)
            if place.path == path and node.event is not None:
                emitted_at = self._emitted_at(node.event)
                prefix = "Fault of " if node.kind is FlowNodeKind.ON_FAULT else ""
                found.append(
                    Lens(
                        place,
                        f"{prefix}{node.event}: emitted at {len(emitted_at)} "
                        f"{self._plural('place', len(emitted_at))}",
                        emitted_at,
                    )
                )
            if place.path == path and node.kind is FlowNodeKind.ON_EVENT:
                undoers = tuple(
                    Place.parse(handler.source)
                    for step in self._model.rollback(node)
                    for handler in step.handlers
                )
                found.append(
                    Lens(
                        place,
                        f"if this fails: {len(undoers)} "
                        f"{self._plural('handler', len(undoers))} "
                        f"{'undoes' if len(undoers) == 1 else 'undo'} earlier steps",
                        undoers,
                    )
                )
            for emission in node.emissions:
                at = Place.parse(emission.source)
                if at.path != path:
                    continue
                receivers = self._receivers(emission.event)
                found.append(
                    Lens(
                        at,
                        f"{emission.event}: received by {len(receivers)} "
                        f"{self._plural('handler', len(receivers))}",
                        receivers,
                    )
                )
        unique = {(lens.place, lens.title): lens for lens in found}
        return tuple(unique[key] for key in sorted(unique))

    def findings(self) -> tuple[Finding, ...]:
        """Return every problem of the flow, each on the line that causes it."""
        found: list[Finding] = []
        for cycle in self._model.cycles():
            loop = " -> ".join(str(node.event) for node in (*cycle, cycle[0]))
            for node, following in zip(cycle, (*cycle[1:], cycle[0])):
                found += [
                    Finding(
                        Place.parse(emission.source),
                        FindingSeverity.ERROR,
                        f"Event cycle: {loop}. This call emits {emission.event}, "
                        f"which leads back to {node.event}.",
                    )
                    for emission in node.emissions
                    if emission.event == following.event
                ]
        for issue in self._model.issues:
            if issue.kind is FlowIssueKind.UNRESOLVED_EMISSION:
                found.append(
                    Finding(
                        Place.parse(issue.subject),
                        FindingSeverity.WARNING,
                        "The event type of this publish call cannot be read from the code.",
                    )
                )
            if issue.kind is FlowIssueKind.NO_SUBSCRIBER:
                found += [
                    Finding(
                        place,
                        FindingSeverity.INFORMATION,
                        f"No handler in this workspace receives {issue.subject}.",
                    )
                    for place in self._emitted_at(issue.subject)
                ]
            if issue.kind is FlowIssueKind.NO_FAULT_HANDLER:
                found += [
                    Finding(
                        place,
                        FindingSeverity.INFORMATION,
                        f"No @on_fault handler undoes {issue.subject} "
                        "when its receiver fails.",
                    )
                    for place in self._emitted_at(issue.subject)
                ]
        return tuple(found)

    def focus(self, path: str, line: int) -> dict[str, object] | None:
        """Describe the flow around the handler or use case at this line.

        Returns None when the line is not inside a method the flow starts from.
        """
        node = self._node_at(path, line)
        if node is None:
            return None
        return {
            "node": self._describe(node),
            "before": self._hops(node, forward=False),
            "after": self._hops(node, forward=True),
            "rollback": [
                {
                    "event": step.event,
                    "handlers": [self._describe(handler) for handler in step.handlers],
                }
                for step in self._model.rollback(node)
            ],
            "cycles": [
                " -> ".join(str(member.event) for member in (*cycle, cycle[0]))
                for cycle in self._model.cycles()
                if node in cycle
            ],
        }

    def _node_at(self, path: str, line: int) -> FlowNode | None:
        """Find the starting method that contains the line, or emits at it."""
        for node in self._model.nodes:
            if any(Place.parse(e.source) == Place(path, line) for e in node.emissions):
                return node
        above = [
            node
            for node in self._model.nodes
            if Place.parse(node.source).path == path
            and Place.parse(node.source).line <= line
        ]
        return max(above, key=lambda n: Place.parse(n.source).line, default=None)

    def _hops(self, start: FlowNode, *, forward: bool) -> list[list[dict[str, object]]]:
        """Walk the flow away from `start`, one list of methods per step."""
        hops: list[list[dict[str, object]]] = []
        seen = {start}
        current = [start]
        while current:
            following: list[FlowNode] = []
            for node in self._model.nodes:
                if node in seen or node.kind is FlowNodeKind.ON_FAULT:
                    continue
                linked = (
                    any(node.event in member.emits for member in current)
                    if forward
                    else any(member.event in node.emits for member in current)
                )
                if linked:
                    seen.add(node)
                    following.append(node)
            if following:
                hops.append([self._describe(node) for node in following])
            current = following
        return hops

    def _describe(self, node: FlowNode) -> dict[str, object]:
        return {
            "kind": node.kind.value,
            "service": node.service,
            "name": node.name,
            "receives": node.event,
            "emits": list(node.emits),
            "place": Place.parse(node.source).to_dict(),
        }

    def _receivers(self, event: str) -> tuple[Place, ...]:
        return tuple(
            sorted(Place.parse(node.source) for node in self._model.receivers(event))
        )

    def _emitted_at(self, event: str) -> tuple[Place, ...]:
        return tuple(
            sorted(
                {
                    Place.parse(emission.source)
                    for node in self._model.nodes
                    for emission in node.emissions
                    if emission.event == event
                }
            )
        )

    def _plural(self, word: str, count: int) -> str:
        return word if count == 1 else f"{word}s"
