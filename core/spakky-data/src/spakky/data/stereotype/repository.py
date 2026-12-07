"""Repository stereotype for data access layer.

This module provides @Repository stereotype for organizing classes
that handle data persistence and retrieval.
"""

from dataclasses import dataclass

from spakky.core.pod.annotations.pod import Pod, PodType


@dataclass(eq=False)
class Repository(Pod):
    """Stereotype for repository classes handling data access.

    Repositories provide an abstraction over data sources,
    implementing data access patterns and queries.
    """

    ...


def repository[T: PodType](obj: T) -> T:
    """Decorator form of `Repository()`.

    Args:
        obj: Class to register with the default settings.

    Returns:
        The same object registered as a `Repository` Pod.
    """
    return Repository()(obj)
