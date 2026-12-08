"""Fail startup when declared transactional methods lack a transaction provider."""

from inspect import iscoroutinefunction
from typing import override

from spakky.core.common.types import get_callable_methods
from spakky.core.pod.annotations.pod import Pod
from spakky.core.pod.interfaces.aware.container_aware import IContainerAware
from spakky.core.pod.interfaces.container import IContainer
from spakky.core.pod.interfaces.post_processor import IPostProcessor

from spakky.data.aspects.transactional import (
    AsyncTransactionalAspect,
    Transactional,
    TransactionalAspect,
)
from spakky.data.persistency.error import TransactionProviderUnavailableError
from spakky.data.persistency.transaction import (
    AbstractAsyncTransaction,
    AbstractTransaction,
)


@Pod()
class TransactionProviderValidationPostProcessor(IPostProcessor, IContainerAware):
    """Require a transaction provider only where ``@Transactional`` is declared.

    The transactional aspects accept a missing provider so an application that
    declares no transactional method starts without one. This post-processor
    moves the failure of a missing provider to startup, before the first call.
    """

    _container: IContainer

    @override
    def set_container(self, container: IContainer) -> None:
        """Receive the registry holding the explicitly registered providers.

        Args:
            container: Registry to look the transaction providers up in.
        """
        self._container = container

    @override
    def post_process(self, pod: object) -> object:
        """Fail when a transactional method of the Pod has no provider.

        A method is checked only when the aspect that intercepts it is
        registered: with ``DataConfig.support_async_mode`` disabled the async
        aspect is absent and async methods are not intercepted at all.

        Args:
            pod: Constructed business or infrastructure Pod.

        Returns:
            The original Pod after validating its transactional methods.

        Raises:
            TransactionProviderUnavailableError: No registered Pod implements
                the transaction contract a declared method requires.
        """
        for _, method in get_callable_methods(pod):
            if not Transactional.exists(method):
                continue
            if iscoroutinefunction(method):
                aspect, provider = AsyncTransactionalAspect, AbstractAsyncTransaction
            else:
                aspect, provider = TransactionalAspect, AbstractTransaction
            if not self._container.contains(aspect):
                continue
            if not self._container.contains(provider):
                raise TransactionProviderUnavailableError(
                    f"{method.__module__}.{method.__qualname__}",
                    provider,
                )
        return pod
