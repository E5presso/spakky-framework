"""Text, JSON, Mermaid, and HTML output of an event-flow model."""

import json
from html import escape
from importlib import resources

from spakky.saga.eventflow.layout import Box, layout
from spakky.saga.eventflow.model import (
    EventFlowModel,
    FlowIssueKind,
    FlowNode,
    FlowNodeKind,
)

_PALETTE_SIZE = 8
_NOT_UNDONE = "(no @on_fault handler: not undone)"
_VIEWER_TEMPLATE = "viewer.html"
_ISSUE_LABELS = {
    FlowIssueKind.UNRESOLVED_EMISSION: "publish call with an unreadable event type",
    FlowIssueKind.NO_SUBSCRIBER: "emitted event without a handler",
    FlowIssueKind.NO_FAULT_HANDLER: "received event without an @on_fault handler",
    FlowIssueKind.EVENT_CYCLE: "events that lead back to themselves",
}


def render_json(model: EventFlowModel) -> str:
    """Return the model as indented JSON."""
    return json.dumps(model.to_dict(), indent=2, ensure_ascii=False)


def _text_branch(
    model: EventFlowModel, event: str, depth: int, path: tuple[str, ...]
) -> list[str]:
    lines: list[str] = []
    for node in model.receivers(event):
        emits = f" -> {', '.join(node.emits)}" if node.emits else ""
        lines.append(f"{'  ' * depth}└─ {node.service}  {node.name}{emits}")
        for emitted in node.emits:
            if emitted not in path:
                lines += _text_branch(model, emitted, depth + 1, (*path, emitted))
    return lines


def render_text(model: EventFlowModel) -> str:
    """Return the flow as an indented tree followed by fault handlers and issues."""
    lines = ["== flow =="]
    entries = [node for node in model.nodes if node.kind is FlowNodeKind.ENTRY]
    for entry in entries:
        lines.append(f"{entry.service}  {entry.name} -> {', '.join(entry.emits)}")
    for root in model.roots():
        lines.append(root)
        lines += _text_branch(model, root, 1, (root,))
    lines.append("")
    lines.append("== on fault ==")
    for node in model.nodes:
        if node.kind is FlowNodeKind.ON_FAULT:
            lines.append(f"Fault[{node.event}] -> {node.service}  {node.name}")
    lines.append("")
    lines.append("== if a handler fails ==")
    for node in model.nodes:
        if node.kind is not FlowNodeKind.ON_EVENT:
            continue
        lines.append(f"{node.service}  {node.name} fails on {node.event}")
        lines += [f"  {line}" for line in _rollback_lines(model, node)]
    lines.append("")
    lines.append("== cycles ==")
    for cycle in model.cycles():
        lines.append(" -> ".join(str(node.event) for node in (*cycle, cycle[0])))
        for node, following in zip(cycle, (*cycle[1:], cycle[0])):
            where = next(e.source for e in node.emissions if e.event == following.event)
            lines.append(
                f"  {node.service}  {node.name} receives {node.event}, "
                f"emits {following.event} at {where}"
            )
    lines.append("")
    lines.append("== issues ==")
    for issue in model.issues:
        lines.append(f"{_ISSUE_LABELS[issue.kind]}: {issue.subject}")
    return "\n".join(lines)


def _rollback_lines(model: EventFlowModel, node: FlowNode) -> list[str]:
    """Return the numbered undo steps of a failing handler."""
    return [
        f"{number}. Fault[{step.event}] -> "
        + (", ".join(f"{h.service}  {h.name}" for h in step.handlers) or _NOT_UNDONE)
        for number, step in enumerate(model.rollback(node), start=1)
    ]


def _mermaid_id(node: FlowNode) -> str:
    return f"{node.service}_{node.name}".replace(".", "_").replace("-", "_")


def render_mermaid(model: EventFlowModel) -> str:
    """Return a Mermaid flowchart; fault handlers hang off their event by a dotted edge."""
    lines = ["flowchart LR"]
    for node in model.nodes:
        identifier = _mermaid_id(node)
        label = f'{identifier}["{node.service}<br/>{node.name}"]'
        match node.kind:
            case FlowNodeKind.ON_EVENT:
                lines.append(f"  {node.event}([{node.event}]) --> {label}")
            case FlowNodeKind.ON_FAULT:
                lines.append(f"  {node.event}([{node.event}]) -. Fault .-> {label}")
            case FlowNodeKind.ENTRY:
                lines.append(f"  {label}")
        for emitted in node.emits:
            lines.append(f"  {identifier} --> {emitted}([{emitted}])")
    return "\n".join(lines)


def render_html(model: EventFlowModel) -> str:
    """Return a self-contained HTML page with the flow drawn as an SVG graph.

    The graph is drawn here, so the page shows it without running scripts. The
    script in the page only adds selection.
    """
    template = (
        resources.files("spakky.saga.eventflow")
        .joinpath(_VIEWER_TEMPLATE)
        .read_text(encoding="utf-8")
    )
    graph = layout(model)
    services = sorted({node.service for node in model.nodes})
    replacements = {
        "__EVENT_FLOW_COUNT__": (
            f"{len(graph.bands)} flows, {len(services)} services, "
            f"{len(model.events)} events, "
            f"{len(model.nodes)} handlers and use cases"
        ),
        "__EVENT_FLOW_LEGEND__": "".join(
            f'<span><i style="background:var(--d{index % _PALETTE_SIZE})"></i>'
            f"{escape(service)}</span>"
            for index, service in enumerate(services)
        ),
        "__EVENT_FLOW_SVG__": graph.to_svg(services),
        "__EVENT_FLOW_DETAILS__": "".join(_detail(model, box) for box in graph.boxes),
        "__EVENT_FLOW_ISSUES__": "".join(
            f'<div class="issue {issue.kind.value}">{escape(issue.subject)}'
            f"<small>{escape(_ISSUE_LABELS[issue.kind])}</small></div>"
            for issue in model.issues
        )
        or "<p>None.</p>",
    }
    for placeholder, value in replacements.items():
        template = template.replace(placeholder, value)
    return template


def _rows(rows: list[tuple[str, str]]) -> str:
    return "".join(f"<dt>{escape(k)}</dt><dd>{escape(v)}</dd>" for k, v in rows)


def _detail(model: EventFlowModel, box: Box) -> str:
    rollback = "[]"
    if box.node is not None:
        node = box.node
        title = f"{node.service}  {node.name}"
        rows = [
            ("kind", node.kind.value),
            ("receives", node.event or "none (use case)"),
            (
                "emits",
                "\n".join(
                    f"{e.event} via {e.via} at {e.source}" for e in node.emissions
                )
                or "none",
            ),
            ("source", node.source),
        ]
        if node.kind is FlowNodeKind.ON_EVENT:
            rows.insert(3, ("if this fails", "\n".join(_rollback_lines(model, node))))
            rollback = json.dumps(
                [
                    [
                        f"event:{step.event}",
                        [f"{h.kind.value}:{h.service}:{h.name}" for h in step.handlers],
                    ]
                    for step in model.rollback(node)
                ]
            )
    else:
        event = next(e for e in model.events if e.name == box.label)
        title = box.label
        rows = [
            ("kind", f"{event.kind.value} event"),
            (
                "declared in",
                f"{event.service}  {event.source}"
                if event.service is not None
                else "outside the analyzed code",
            ),
            (
                "emitted by",
                ", ".join(
                    f"{n.service} {n.name}" for n in model.nodes if box.label in n.emits
                )
                or "not in the analyzed code",
            ),
            (
                "received by",
                ", ".join(f"{n.service} {n.name}" for n in model.receivers(box.label))
                or "none",
            ),
            (
                "on fault",
                ", ".join(
                    f"{n.service} {n.name}"
                    for n in model.nodes
                    if n.kind is FlowNodeKind.ON_FAULT and n.event == box.label
                )
                or "none",
            ),
        ]
    return (
        f'<div class="detail" data-id="{escape(box.identifier)}" '
        f'data-rollback="{escape(rollback)}">'
        f"<h3>{escape(title)}</h3><dl>{_rows(rows)}</dl></div>"
    )
