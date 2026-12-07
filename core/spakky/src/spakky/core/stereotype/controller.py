"""Controller stereotype for grouping request handlers.

This module provides @Controller stereotype for organizing classes
that handle external requests (HTTP, CLI, etc.).
"""

from dataclasses import dataclass

from spakky.core.pod.annotations.pod import Pod, PodType


@dataclass(eq=False)
class Controller(Pod):
    """Stereotype for controller classes handling external requests.

    Controllers typically contain route handlers, command handlers,
    or other request processing methods.
    """

    ...


def controller[T: PodType](obj: T) -> T:
    """Decorator form of `Controller()`.

    Args:
        obj: Class to register with the default settings.

    Returns:
        The same object registered as a `Controller` Pod.
    """
    return Controller()(obj)
