"""Text, JSON, Mermaid, and HTML output of an event-flow model."""

import json
from importlib import resources

from spakky.saga.eventflow.model import (
    EventFlowModel,
    FlowIssueKind,
    FlowNode,
    FlowNodeKind,
)

_MODEL_PLACEHOLDER = "__EVENT_FLOW_MODEL__"
_VIEWER_TEMPLATE = "viewer.html"
_ISSUE_LABELS = {
    FlowIssueKind.UNRESOLVED_EMISSION: "publish call with an unreadable event type",
    FlowIssueKind.NO_SUBSCRIBER: "emitted event without a handler",
    FlowIssueKind.NO_FAULT_HANDLER: "received event without an @on_fault handler",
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
    lines.append("== issues ==")
    for issue in model.issues:
        lines.append(f"{_ISSUE_LABELS[issue.kind]}: {issue.subject}")
    return "\n".join(lines)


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
    """Return a self-contained HTML page that draws the flow as an interactive graph."""
    template = (
        resources.files("spakky.saga.eventflow")
        .joinpath(_VIEWER_TEMPLATE)
        .read_text(encoding="utf-8")
    )
    payload = json.dumps(model.to_dict(), ensure_ascii=False).replace("</", "<\\/")
    return template.replace(_MODEL_PLACEHOLDER, payload)
