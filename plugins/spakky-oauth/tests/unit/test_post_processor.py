"""Tests for starting an application without the application-owned OAuth stores."""

from datetime import UTC, datetime

import pytest
from pydantic import SecretStr
from spakky.core.application.application import SpakkyApplication
from spakky.core.application.application_context import ApplicationContext
from spakky.core.pod.annotations.pod import Pod
from spakky.core.stereotype.usecase import UseCase

from spakky.plugins.oauth.client import OAuthClient
from spakky.plugins.oauth.config import OAuthClientRegistration, OAuthConfig
from spakky.plugins.oauth.error import OAuthStoreUnavailableError
from spakky.plugins.oauth.main import initialize
from spakky.plugins.oauth.store import (
    InMemoryOAuthAuthorizationStateStore,
    InMemoryOAuthTokenStore,
    IOAuthAuthorizationStateStore,
    IOAuthTokenStore,
    UnavailableOAuthAuthorizationStateStore,
    UnavailableOAuthTokenStore,
)
from spakky.plugins.oauth.token import (
    OAuthPendingAuthorization,
    OAuthTokenKey,
    OAuthTokenSet,
)

_KEY = OAuthTokenKey(client="example", subject="user-1")


@Pod()
class _TokenStore(InMemoryOAuthTokenStore):
    """Application-registered token store."""


@Pod()
class _StateStore(InMemoryOAuthAuthorizationStateStore):
    """Application-registered authorization state store."""


@UseCase()
class _PlainUseCase:
    """Use case that does not sign anyone in."""

    def execute(self) -> str:
        return "done"


@UseCase()
class _SignInUseCase:
    """Use case that injects the OAuth client."""

    def __init__(self, client: OAuthClient) -> None:
        self.client = client


@UseCase()
class _OptionalSignInUseCase:
    """Use case that injects the OAuth client as an optional dependency."""

    def __init__(self, client: OAuthClient | None) -> None:
        self.client = client


def test_oauth_plugin_without_stores_and_client_user_expect_start() -> None:
    """The plugin alone starts when no Pod injects the client."""
    app = SpakkyApplication(ApplicationContext())
    initialize(app)
    app.add(_PlainUseCase).start()
    try:
        assert app.container.get(_PlainUseCase).execute() == "done"
    finally:
        app.stop()


def test_oauth_plugin_client_user_without_stores_expect_startup_error() -> None:
    """Injecting the client without any store fails at startup naming both stores."""
    app = SpakkyApplication(ApplicationContext())
    initialize(app)
    app.add(_SignInUseCase)
    with pytest.raises(OAuthStoreUnavailableError) as raised:
        app.start()
    assert raised.value.store_types == (
        IOAuthTokenStore,
        IOAuthAuthorizationStateStore,
    )
    assert raised.value.required_by == (f"{_SignInUseCase.__module__}._SignInUseCase",)


def test_oauth_plugin_optional_client_user_with_one_store_expect_missing_store_named() -> (
    None
):
    """Only the store the application did not register is reported as missing."""
    app = SpakkyApplication(ApplicationContext())
    initialize(app)
    app.add(_TokenStore).add(_OptionalSignInUseCase)
    with pytest.raises(OAuthStoreUnavailableError) as raised:
        app.start()
    assert raised.value.store_types == (IOAuthAuthorizationStateStore,)
    assert raised.value.required_by == (
        f"{_OptionalSignInUseCase.__module__}._OptionalSignInUseCase",
    )


def test_oauth_plugin_client_user_with_stores_expect_start() -> None:
    """With both stores registered the client is injected as before."""
    app = SpakkyApplication(ApplicationContext())
    initialize(app)
    app.add(_TokenStore).add(_StateStore).add(_SignInUseCase).start()
    try:
        usecase = app.container.get(_SignInUseCase)
        assert isinstance(usecase.client, OAuthClient)
    finally:
        app.stop()


async def test_oauth_client_resolved_directly_without_stores_expect_store_error() -> (
    None
):
    """A client taken from the container without stores fails on first store use."""
    registration = OAuthClientRegistration(
        authorization_endpoint="https://auth.example.test/authorize",
        token_endpoint="https://auth.example.test/token",
        client_id="my-app",
    )
    config = OAuthConfig().model_copy(update={"clients": {"example": registration}})
    client = OAuthClient(config, None, None)
    with pytest.raises(OAuthStoreUnavailableError) as raised:
        await client.access_token("example", "user-1")
    assert raised.value.store_types == (IOAuthTokenStore,)
    assert raised.value.required_by == ()


async def test_unavailable_token_store_expect_every_operation_fails() -> None:
    """The stand-in token store never keeps or returns tokens."""
    store = UnavailableOAuthTokenStore()
    tokens = OAuthTokenSet(client_id="my-app", access_token=SecretStr("token"))
    with pytest.raises(OAuthStoreUnavailableError):
        await store.load(_KEY)
    with pytest.raises(OAuthStoreUnavailableError):
        await store.save(_KEY, tokens)
    with pytest.raises(OAuthStoreUnavailableError) as raised:
        await store.delete(_KEY)
    assert raised.value.store_types == (IOAuthTokenStore,)


async def test_unavailable_state_store_expect_every_operation_fails() -> None:
    """The stand-in state store never keeps or returns pending authorizations."""
    store = UnavailableOAuthAuthorizationStateStore()
    pending = OAuthPendingAuthorization(
        key=_KEY,
        client_id="my-app",
        redirect_uri="https://app.example.test/callback",
        code_verifier=SecretStr("verifier"),
        expires_at=datetime(2026, 11, 13, 9, 0, tzinfo=UTC),
    )
    with pytest.raises(OAuthStoreUnavailableError):
        await store.save("state", pending)
    with pytest.raises(OAuthStoreUnavailableError) as raised:
        await store.take("state")
    assert raised.value.store_types == (IOAuthAuthorizationStateStore,)
