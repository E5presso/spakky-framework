"""Fail startup when Pods use the OAuth client without application stores."""

from typing import override

from spakky.core.common.types import is_optional, remove_none
from spakky.core.pod.annotations.pod import Pod
from spakky.core.pod.interfaces.aware.container_aware import IContainerAware
from spakky.core.pod.interfaces.container import IContainer
from spakky.core.pod.interfaces.post_processor import IPostProcessor

from spakky.plugins.oauth.client import OAuthClient
from spakky.plugins.oauth.error import OAuthStoreUnavailableError
from spakky.plugins.oauth.store import (
    IOAuthAuthorizationStateStore,
    IOAuthTokenStore,
)


@Pod()
class OAuthStoreValidationPostProcessor(IPostProcessor, IContainerAware):
    """Require the application-owned stores only where the client is injected.

    ``OAuthClient`` accepts missing stores so an application that never uses it
    starts without them. This post-processor moves the failure of a missing
    store to startup when a registered Pod declares the client as a dependency.
    """

    _container: IContainer

    @override
    def set_container(self, container: IContainer) -> None:
        """Receive the registry holding the application-registered stores.

        Args:
            container: Registry to look the stores and client users up in.
        """
        self._container = container

    @override
    def post_process(self, pod: object) -> object:
        """Fail when the client is injected somewhere but a store is missing.

        Args:
            pod: Constructed business or infrastructure Pod.

        Returns:
            The original Pod; only the OAuth client triggers validation.

        Raises:
            OAuthStoreUnavailableError: A registered Pod depends on the client
                and no Pod implements one of the store contracts.
        """
        if not isinstance(pod, OAuthClient):
            return pod
        missing = tuple(
            store_type
            for store_type in (IOAuthTokenStore, IOAuthAuthorizationStateStore)
            if not self._container.contains(store_type)
        )
        required_by = tuple(
            sorted(
                f"{candidate.target.__module__}.{candidate.target.__qualname__}"
                for candidate in self._container.pods.values()
                if self._requires_client(candidate)
            )
        )
        if len(missing) > 0 and len(required_by) > 0:
            raise OAuthStoreUnavailableError(required_by, missing)
        return pod

    def _requires_client(self, candidate: Pod) -> bool:
        for dependency in candidate.dependencies.values():
            requested = (
                remove_none(dependency.type_)
                if is_optional(dependency.type_)
                else dependency.type_
            )
            if requested is OAuthClient:
                return True
        return False
