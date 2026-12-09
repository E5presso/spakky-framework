"""Actuator view of the Pods in the running container."""

from typing import override

from spakky.core.pod.annotations.pod import Pod
from spakky.core.pod.instantiation import PodInstantiationRecord
from spakky.core.pod.interfaces.application_context import IApplicationContext
from spakky.core.pod.interfaces.aware.application_context_aware import (
    IApplicationContextAware,
)

from spakky.actuator.result import (
    ActuatorPodsResult,
    PodDependencyResult,
    PodResult,
    PodScopeName,
)


@Pod()
class ActuatorPodsService(IApplicationContextAware):
    """Report every registered Pod with its instantiation and injections."""

    __application_context: IApplicationContext

    @override
    def set_application_context(self, application_context: IApplicationContext) -> None:
        """Set the application context whose Pods are reported."""
        self.__application_context = application_context

    def evaluate_pods(self) -> ActuatorPodsResult:
        """Return every registered Pod, ordered by name."""
        records = self.__application_context.instantiation_records
        return ActuatorPodsResult.from_pods(
            tuple(
                self._pod_result(pod, records.get(name))
                for name, pod in self.__application_context.pods.items()
            )
        )

    def _pod_result(self, pod: Pod, record: PodInstantiationRecord | None) -> PodResult:
        target = pod.target
        scope = PodScopeName(pod.scope.name.lower())
        if record is None:
            return PodResult(
                name=pod.name,
                module=target.__module__,
                qualname=target.__qualname__,
                scope=scope,
                instantiated=False,
            )
        return PodResult(
            name=pod.name,
            module=target.__module__,
            qualname=target.__qualname__,
            scope=scope,
            instantiated=True,
            elapsed_seconds=record.elapsed_seconds,
            instantiation_count=record.instantiation_count,
            dependencies=tuple(
                PodDependencyResult(
                    parameter=injection.parameter,
                    pods=injection.pod_names,
                )
                for injection in record.injections
            ),
        )
