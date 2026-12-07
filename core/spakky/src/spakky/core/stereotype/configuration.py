"""Configuration stereotype for organizing configuration Pods.

This module provides @Configuration stereotype for grouping related
configuration and factory method Pods.
"""

from dataclasses import dataclass

from spakky.core.pod.annotations.pod import Pod, PodType


@dataclass(eq=False)
class Configuration(Pod):
    """Stereotype for configuration classes containing factory methods.

    Classes decorated with @Configuration typically contain @Pod-annotated
    factory methods that produce other Pods.
    """

    ...


def configuration[T: PodType](obj: T) -> T:
    """Decorator form of `Configuration()`.

    Args:
        obj: Class to register with the default settings.

    Returns:
        The same object registered as a `Configuration` Pod.
    """
    return Configuration()(obj)
