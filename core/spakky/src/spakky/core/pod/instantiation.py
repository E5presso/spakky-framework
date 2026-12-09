"""Records of the Pods an application context has instantiated.

The context writes one record per Pod each time it creates an instance, so a
tool that inspects a running application can tell which Pods exist, how long
each took to create and which Pods were injected into each constructor
parameter.
"""

from spakky.core.common.mutability import Immutable

type PodName = str
type DependencyParameterName = str
type InstantiationElapsedSeconds = float
type InstantiationCount = int


class PodInjectionRecord(Immutable):
    """The Pods one constructor parameter received."""

    parameter: DependencyParameterName
    """Name of the constructor or factory parameter."""

    pod_names: tuple[PodName, ...]
    """Names of the injected Pods: one for a single dependency, every element
    for a collection, none when an optional dependency had no Pod."""


class PodInstantiationRecord(Immutable):
    """The latest instantiation of one Pod."""

    pod_name: PodName
    """Name of the instantiated Pod."""

    elapsed_seconds: InstantiationElapsedSeconds
    """Seconds the constructor and the post-processors of this Pod took.

    The instantiation of its dependencies happens before and is not counted.
    """

    instantiation_count: InstantiationCount
    """How many instances the context has created; above one only for Pods
    that are not singletons."""

    injections: tuple[PodInjectionRecord, ...]
    """What each dependency parameter received, in parameter order."""
