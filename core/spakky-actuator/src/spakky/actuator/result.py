"""Transport-neutral actuator result contracts."""

from collections.abc import Mapping
from enum import StrEnum
from typing import Self

from spakky.core.common.mutability import field, Immutable


class HealthStatus(StrEnum):
    """Aggregate or component health status."""

    HEALTHY = "healthy"
    UNHEALTHY = "unhealthy"


class ActuatorEndpoint(StrEnum):
    """Transport-neutral actuator endpoint kinds."""

    HEALTH = "health"
    READINESS = "readiness"
    LIVENESS = "liveness"


class ComponentHealthResult(Immutable):
    """Health result for one actuator component."""

    name: str
    status: HealthStatus
    required: bool = True
    details: Mapping[str, object] = field(default_factory=dict)

    @classmethod
    def healthy(
        cls,
        name: str,
        *,
        required: bool = True,
        details: Mapping[str, object] | None = None,
    ) -> Self:
        """Create a healthy component result."""
        return cls(
            name=name,
            status=HealthStatus.HEALTHY,
            required=required,
            details=_sorted_mapping(details),
        )

    @classmethod
    def unhealthy(
        cls,
        name: str,
        *,
        required: bool = True,
        details: Mapping[str, object] | None = None,
    ) -> Self:
        """Create an unhealthy component result."""
        return cls(
            name=name,
            status=HealthStatus.UNHEALTHY,
            required=required,
            details=_sorted_mapping(details),
        )


class ActuatorHealthResult(Immutable):
    """Aggregate actuator health result."""

    endpoint: ActuatorEndpoint
    status: HealthStatus
    components: tuple[ComponentHealthResult, ...] = field(default_factory=tuple)

    @classmethod
    def healthy_baseline(cls, endpoint: ActuatorEndpoint) -> Self:
        """Create deterministic healthy baseline result for no probes."""
        return cls(endpoint=endpoint, status=HealthStatus.HEALTHY)

    @classmethod
    def from_components(
        cls,
        endpoint: ActuatorEndpoint,
        components: tuple[ComponentHealthResult, ...],
    ) -> Self:
        """Create aggregate result from component results."""
        ordered_components = tuple(sorted(components, key=lambda item: item.name))
        if not ordered_components:
            return cls.healthy_baseline(endpoint)
        status = HealthStatus.HEALTHY
        for component in ordered_components:
            if component.required and component.status is HealthStatus.UNHEALTHY:
                status = HealthStatus.UNHEALTHY
                break
        return cls(
            endpoint=endpoint,
            status=status,
            components=ordered_components,
        )


class ActuatorInfoResult(Immutable):
    """Transport-neutral actuator info result."""

    info: Mapping[str, object] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, info: Mapping[str, object]) -> Self:
        """Create deterministic info result from a mapping."""
        return cls(info=_sorted_mapping(info))


type PodName = str
type PodModuleName = str
type PodQualifiedName = str
type DependencyParameterName = str


class PodScopeName(StrEnum):
    """Scope of a Pod as the actuator reports it."""

    SINGLETON = "singleton"
    PROTOTYPE = "prototype"
    CONTEXT = "context"


class PodDependencyResult(Immutable):
    """The Pods one constructor parameter received in the running container."""

    parameter: DependencyParameterName
    pods: tuple[PodName, ...]
    """Names of the injected Pods; empty when an optional dependency had none."""


class PodResult(Immutable):
    """One registered Pod and what the running container did with it."""

    name: PodName
    module: PodModuleName
    """Module that declares the decorated class or function."""
    qualname: PodQualifiedName
    """Qualified name of the decorated class or function within its module."""
    scope: PodScopeName
    instantiated: bool
    """Whether the container has created an instance of this Pod."""
    elapsed_seconds: float | None = None
    """Seconds the latest instantiation took; None while not instantiated."""
    instantiation_count: int = 0
    dependencies: tuple[PodDependencyResult, ...] = field(default_factory=tuple)
    """What each parameter received in the latest instantiation; empty while
    not instantiated."""


class ActuatorPodsResult(Immutable):
    """Every Pod of the running container, ordered by name."""

    pods: tuple[PodResult, ...] = field(default_factory=tuple)

    @classmethod
    def from_pods(cls, pods: tuple[PodResult, ...]) -> Self:
        """Create a deterministic result ordered by Pod name."""
        return cls(pods=tuple(sorted(pods, key=lambda pod: pod.name)))


def _sorted_mapping(values: Mapping[str, object] | None) -> dict[str, object]:
    if values is None:
        return {}
    return {key: values[key] for key in sorted(values)}
