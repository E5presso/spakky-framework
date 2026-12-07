"""Static discovery of the event flow declared by `@on_event` and `@on_fault` handlers."""

from spakky.saga.eventflow.analyzer import analyze
from spakky.saga.eventflow.model import (
    Emission,
    EventFlowModel,
    EventInfo,
    EventKind,
    FlowIssue,
    FlowIssueKind,
    FlowNode,
    FlowNodeKind,
    RollbackStep,
)
from spakky.saga.eventflow.render import (
    render_html,
    render_json,
    render_mermaid,
    render_text,
)

__all__ = [
    "Emission",
    "EventFlowModel",
    "EventInfo",
    "EventKind",
    "FlowIssue",
    "FlowIssueKind",
    "FlowNode",
    "FlowNodeKind",
    "RollbackStep",
    "analyze",
    "render_html",
    "render_json",
    "render_mermaid",
    "render_text",
]
