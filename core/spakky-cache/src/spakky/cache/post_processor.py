"""Fail startup when declared cache methods lack a cache backend."""

from typing import override

from spakky.core.common.types import get_callable_methods
from spakky.core.pod.annotations.pod import Pod
from spakky.core.pod.interfaces.aware.container_aware import IContainerAware
from spakky.core.pod.interfaces.container import IContainer
from spakky.core.pod.interfaces.post_processor import IPostProcessor

from spakky.cache.annotation import CacheEvict, Cacheable
from spakky.cache.error import CacheProviderUnavailableError
from spakky.cache.interfaces.cache import ICache


@Pod()
class CacheProviderValidationPostProcessor(IPostProcessor, IContainerAware):
    """Require a cache backend only where a cache annotation is declared.

    The cache aspects accept a missing backend so an application that declares
    no cached method starts without one. This post-processor moves the failure
    of a missing backend to startup, before the first call.
    """

    _container: IContainer

    @override
    def set_container(self, container: IContainer) -> None:
        """Receive the registry holding the explicitly registered backends.

        Args:
            container: Registry to look the cache backend up in.
        """
        self._container = container

    @override
    def post_process(self, pod: object) -> object:
        """Fail when a cache-annotated method of the Pod has no backend.

        Args:
            pod: Constructed business or infrastructure Pod.

        Returns:
            The original Pod after validating its cache-annotated methods.

        Raises:
            CacheProviderUnavailableError: A method declares ``@cacheable`` or
                ``@cache_evict`` and no registered Pod implements ``ICache``.
        """
        for _, method in get_callable_methods(pod):
            if not (Cacheable.exists(method) or CacheEvict.exists(method)):
                continue
            if not self._container.contains(ICache):
                raise CacheProviderUnavailableError(
                    f"{method.__module__}.{method.__qualname__}",
                    ICache,
                )
        return pod
