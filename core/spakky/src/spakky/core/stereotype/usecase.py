"""UseCase stereotype for encapsulating business logic.

This module provides @UseCase stereotype for organizing classes
that implement application-specific business rules.
"""

from dataclasses import dataclass

from spakky.core.pod.annotations.pod import Pod, PodType


@dataclass(eq=False)
class UseCase(Pod):
    """Stereotype for use case classes encapsulating business logic.

    UseCases represent application-specific business operations,
    orchestrating domain entities and services to fulfill requirements.
    """

    ...


def use_case[T: PodType](obj: T) -> T:
    """Decorator form of `UseCase()`.

    Args:
        obj: Class to register with the default settings.

    Returns:
        The same object registered as a `UseCase` Pod.
    """
    return UseCase()(obj)
