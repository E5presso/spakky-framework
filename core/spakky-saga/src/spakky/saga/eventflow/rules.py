"""What the analysis knows about Spakky: the names that make code part of an event flow."""

from spakky.saga.eventflow.model import EventKind, FlowNodeKind

EVENT_ROOTS = {
    "AbstractDomainEvent": EventKind.DOMAIN,
    "AbstractIntegrationEvent": EventKind.INTEGRATION,
    "AbstractEvent": EventKind.UNKNOWN,
}
"""Framework base classes of events, by the kind an event deriving from them has."""

PUBLISHER_TYPES = frozenset(
    {"IEventBus", "IAsyncEventBus", "IEventPublisher", "IAsyncEventPublisher"}
)
"""Framework ports whose `send`/`publish` puts an event on its way."""

PUBLISH_METHODS = frozenset({"send", "publish"})
AGGREGATE_EMIT_METHOD = "add_event"

HANDLER_DECORATORS = frozenset({"EventHandler", "event_handler"})
USE_CASE_DECORATORS = frozenset({"UseCase", "use_case"})
START_DECORATORS = {
    "on_event": FlowNodeKind.ON_EVENT,
    "on_fault": FlowNodeKind.ON_FAULT,
}
USE_CASE_METHOD = "run"

GENERIC_RETURNS = {
    ("IGenericRepository", "get"): 0,
    ("IGenericRepository", "get_or_none"): 0,
    ("IGenericRepository", "save"): 0,
    ("IGenericRepository", "delete"): 0,
    ("IAsyncGenericRepository", "get"): 0,
    ("IAsyncGenericRepository", "get_or_none"): 0,
    ("IAsyncGenericRepository", "save"): 0,
    ("IAsyncGenericRepository", "delete"): 0,
}
"""Framework generic ports: the type argument a method returns.

Their source is outside the analyzed tree, so their signatures are recorded
here. `IAsyncGenericRepository[Order, UUID].get` returns argument 0, `Order`.
"""

GENERIC_ELEMENT_RETURNS = {
    ("IGenericRepository", "range"): 0,
    ("IGenericRepository", "save_all"): 0,
    ("IGenericRepository", "delete_all"): 0,
    ("IAsyncGenericRepository", "range"): 0,
    ("IAsyncGenericRepository", "save_all"): 0,
    ("IAsyncGenericRepository", "delete_all"): 0,
}
"""Framework generic ports: the type argument a method returns a sequence of."""

TRANSPARENT_WRAPPERS = frozenset(
    {"Awaitable", "Coroutine", "Optional", "Annotated", "Final", "ClassVar", "Required"}
)
"""Annotations whose value is the wrapped type as far as calls are concerned."""

ELEMENT_CONTAINERS = frozenset(
    {
        "list",
        "set",
        "frozenset",
        "tuple",
        "Sequence",
        "Iterable",
        "Iterator",
        "Collection",
        "AsyncIterable",
        "AsyncIterator",
        "List",
        "Set",
    }
)
"""Annotations whose iteration yields their first type argument."""

CONTAINER_TYPE = "(container)"
