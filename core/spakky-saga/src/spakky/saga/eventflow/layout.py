"""Places the nodes of an event-flow model on a left-to-right layered graph."""

from dataclasses import dataclass, field
from html import escape

from spakky.saga.eventflow.model import EventFlowModel, FlowNode, FlowNodeKind

_COLUMN = 232
_ROW = 64
_WIDTH = 190
_HEIGHT = 40
_PADDING = 28
_PALETTE_SIZE = 8
_EVENT_RADIUS = 20
_METHOD_RADIUS = 6
_UNDO_BEND = 40
_UNDO_DROP = 34
_BAND_TITLE = 30
_BAND_BASELINE = 14
_BAND_GAP = 36


@dataclass(slots=True)
class Box:
    """One drawn node: an event, or a handler or use-case method."""

    identifier: str
    label: str
    node: FlowNode | None
    """The method this box stands for; None for an event."""
    kind: str
    """CSS class of an event box: its event kind."""
    not_undone: bool = False
    """True for an event on a rollback path that no `@on_fault` handler undoes."""
    layer: int = 0
    x: int = 0
    y: int = 0


@dataclass(slots=True)
class Edge:
    """A line from one box to another."""

    start: Box
    end: Box
    fault: bool
    undo: bool = False
    """True for a line from one `@on_fault` handler to the one that runs after it."""


@dataclass(slots=True)
class Band:
    """The strip of the drawing that holds one flow."""

    title: str
    y: int


@dataclass(slots=True)
class Graph:
    """Boxes and edges with their positions."""

    boxes: list[Box] = field(default_factory=list[Box])
    edges: list[Edge] = field(default_factory=list[Edge])
    bands: list[Band] = field(default_factory=list[Band])
    width: int = 0
    height: int = 0

    def to_svg(self, services: list[str]) -> str:
        """Return the graph as an `<svg>` element."""
        parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.width}" '
            f'height="{self.height}" viewBox="0 0 {self.width} {self.height}">'
        ]
        parts.append(
            '<defs><marker id="undo" viewBox="0 0 10 10" refX="9" refY="5" '
            'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
            '<path class="undohead" d="M0,0 L10,5 L0,10 z"/></marker></defs>'
        )
        for edge in self.edges:
            if edge.undo:
                parts.append(self._undo(edge))
                continue
            x1, y1 = edge.start.x + _WIDTH, edge.start.y + _HEIGHT // 2
            x2, y2 = edge.end.x, edge.end.y + _HEIGHT // 2
            bend = (x2 - x1) // 2
            link = (
                f'data-from="{escape(edge.start.identifier)}" '
                f'data-to="{escape(edge.end.identifier)}"'
            )
            parts.append(
                f'<path class="edge{" fault" if edge.fault else ""}" {link} '
                f'd="M{x1},{y1} C{x1 + bend},{y1} {x2 - bend},{y2} {x2},{y2}"/>'
            )
            if edge.fault:
                parts.append(
                    f'<text class="faultlabel" {link} text-anchor="middle" '
                    f'x="{(x1 + x2) // 2}" y="{(y1 + y2) // 2 - 5}">Fault</text>'
                )
        for number, band in enumerate(self.bands, start=1):
            parts.append(
                f'<text class="band" x="{_PADDING}" y="{band.y + _BAND_BASELINE}">'
                f"flow {number} of {len(self.bands)}: {escape(band.title)}</text>"
            )
        for box in self.boxes:
            parts.append(self._box(box, services))
        parts.append("</svg>")
        return "".join(parts)

    def _undo(self, edge: Edge) -> str:
        """Draw the line that runs backward from one undo handler to the next."""
        x1, y1 = edge.start.x, edge.start.y + _HEIGHT // 2
        x2, y2 = edge.end.x + _WIDTH, edge.end.y + _HEIGHT // 2
        bend = max((x1 - x2) // 2, _UNDO_BEND)
        low = max(y1, y2) + _UNDO_DROP
        return (
            f'<path class="edge undo" marker-end="url(#undo)" '
            f'data-from="{escape(edge.start.identifier)}" '
            f'data-to="{escape(edge.end.identifier)}" '
            f'd="M{x1},{y1} C{x1 - bend},{low} {x2 + bend},{low} {x2},{y2}"/>'
        )

    def _box(self, box: Box, services: list[str]) -> str:
        if box.node is None:
            css = f"node event {box.kind}{' notundone' if box.not_undone else ''}"
            radius = _EVENT_RADIUS
            lines = (
                f'<text class="service" text-anchor="middle" x="{_WIDTH // 2}" y="15">'
                f"{escape(box.kind)} event</text>"
                f'<text text-anchor="middle" x="{_WIDTH // 2}" y="31">'
                f"{escape(box.label)}</text>"
            )
        else:
            palette = services.index(box.node.service) % _PALETTE_SIZE
            css = f"node method svc{palette}"
            radius = _METHOD_RADIUS
            lines = (
                f'<text class="service" x="10" y="15">{escape(box.node.service)}</text>'
                f'<text x="10" y="31">{escape(box.label)}</text>'
            )
        return (
            f'<g class="{css}" data-id="{escape(box.identifier)}" '
            f'transform="translate({box.x},{box.y})">'
            f'<rect width="{_WIDTH}" height="{_HEIGHT}" rx="{radius}"/>{lines}</g>'
        )


def layout(model: EventFlowModel) -> Graph:
    """Layer the flow left to right: each box sits one column after its latest input."""
    graph = Graph()
    events: dict[str, Box] = {}
    kinds = {event.name: event.kind.value for event in model.events}

    def event_box(name: str) -> Box:
        if name not in events:
            events[name] = Box(f"event:{name}", name, None, kinds.get(name, "unknown"))
            graph.boxes.append(events[name])
        return events[name]

    for node in model.nodes:
        box = Box(f"{node.kind.value}:{node.service}:{node.name}", node.name, node, "")
        graph.boxes.append(box)
        if node.event is not None:
            graph.edges.append(
                Edge(event_box(node.event), box, node.kind is FlowNodeKind.ON_FAULT)
            )
        for emitted in node.emits:
            graph.edges.append(Edge(box, event_box(emitted), False))

    for _ in graph.boxes:
        moved = False
        for edge in graph.edges:
            if edge.end.layer < edge.start.layer + 1:
                edge.end.layer = edge.start.layer + 1
                moved = True
        if not moved:
            break

    methods = {box.node: box for box in graph.boxes if box.node is not None}
    undoers: dict[str, list[FlowNode]] = {}
    for node in model.nodes:
        if node.kind is FlowNodeKind.ON_FAULT and node.event is not None:
            undoers.setdefault(node.event, []).append(node)
    for node in model.nodes:
        if node.kind is not FlowNodeKind.ON_EVENT:
            continue
        for step in model.rollback(node):
            if not step.handlers:
                event_box(step.event).not_undone = True
    for event, handlers in undoers.items():
        # Walk back past events nothing undoes to the nearest ones that are undone.
        pending = [event]
        seen: set[str] = set()
        while pending:
            current = pending.pop()
            for emitter in model.nodes:
                earlier = emitter.event
                if (
                    emitter.kind is not FlowNodeKind.ON_EVENT
                    or current not in emitter.emits
                    or earlier is None
                    or earlier in seen
                ):
                    continue
                seen.add(earlier)
                if earlier not in undoers:
                    pending.append(earlier)
                    continue
                graph.edges += [
                    Edge(methods[start], methods[end], False, True)
                    for start in handlers
                    for end in undoers[earlier]
                ]

    # Boxes joined by any line belong to one flow; each flow gets its own band.
    flow_of = {box.identifier: index for index, box in enumerate(graph.boxes)}
    for _ in graph.boxes:
        merged = False
        for edge in graph.edges:
            low = min(flow_of[edge.start.identifier], flow_of[edge.end.identifier])
            for end in (edge.start, edge.end):
                if flow_of[end.identifier] != low:
                    flow_of[end.identifier] = low
                    merged = True
        if not merged:
            break
    flows: dict[int, list[Box]] = {}
    for box in graph.boxes:
        flows.setdefault(flow_of[box.identifier], []).append(box)

    top = _PADDING
    deepest = 0
    for members in sorted(flows.values(), key=_flow_title):
        graph.bands.append(Band(_flow_title(members), top))
        top += _BAND_TITLE
        columns: dict[int, list[Box]] = {}
        for box in members:
            columns.setdefault(box.layer, []).append(box)
        rows: dict[str, int] = {}
        for layer in sorted(columns):
            boxes = columns[layer]
            boxes.sort(
                key=lambda b: (
                    b.node is not None and b.node.kind is FlowNodeKind.ON_FAULT,
                    min(
                        (
                            rows[e.start.identifier]
                            for e in graph.edges
                            if e.end is b and e.start.identifier in rows
                        ),
                        default=0,
                    ),
                    b.label,
                )
            )
            for row, box in enumerate(boxes):
                rows[box.identifier] = row
                box.x = _PADDING + layer * _COLUMN
                box.y = top + row * _ROW
        top += max(len(boxes) for boxes in columns.values()) * _ROW + _BAND_GAP
        deepest = max(deepest, max(columns))
    graph.width = _PADDING * 2 + (deepest + 1) * _COLUMN
    graph.height = top + _PADDING
    return graph


def _flow_title(members: list[Box]) -> str:
    """Name a flow after the use cases that start it, or its first events."""
    entries = sorted(
        box.label
        for box in members
        if box.node is not None and box.node.kind is FlowNodeKind.ENTRY
    )
    first = min(box.layer for box in members)
    return ", ".join(
        entries or sorted(box.label for box in members if box.layer == first)
    )
