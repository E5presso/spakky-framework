"""Fail startup when the outbox has no storage or transport provider."""

from typing import override

from spakky.core.pod.annotations.pod import Pod
from spakky.core.pod.interfaces.aware.container_aware import IContainerAware
from spakky.core.pod.interfaces.container import IContainer
from spakky.core.pod.interfaces.post_processor import IPostProcessor
from spakky.event.event_publisher import IAsyncEventTransport, IEventTransport

from spakky.outbox.error import OutboxProviderUnavailableError
from spakky.outbox.ports.storage import IAsyncOutboxStorage, IOutboxStorage


@Pod()
class OutboxProviderValidationPostProcessor(IPostProcessor, IContainerAware):
    """Require the outbox storage and transport providers before any Pod is built.

    The outbox event buses take a storage and the relays take a storage and a
    transport as constructor dependencies. Without this check a missing
    provider surfaces as a generic dependency injection error on whichever of
    them is built first. The check runs when the container hands itself over,
    which happens before the application builds its Pods, so startup fails
    with every missing contract at once.
    """

    @override
    def set_container(self, container: IContainer) -> None:
        """Fail when a storage or transport contract has no registered Pod.

        Args:
            container: Registry to look the providers up in.

        Raises:
            OutboxProviderUnavailableError: No registered Pod implements one or
                more of the contracts the outbox Pods depend on.
        """
        missing = tuple(
            provider_type
            for provider_type in (
                IOutboxStorage,
                IAsyncOutboxStorage,
                IEventTransport,
                IAsyncEventTransport,
            )
            if not container.contains(provider_type)
        )
        if missing:
            raise OutboxProviderUnavailableError(missing)

    @override
    def post_process(self, pod: object) -> object:
        """Leave every Pod as it is; validation already ran.

        Args:
            pod: Constructed Pod.

        Returns:
            The same Pod.
        """
        return pod
