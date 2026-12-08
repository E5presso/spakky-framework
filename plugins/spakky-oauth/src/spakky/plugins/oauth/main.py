"""Plugin initialization for the OAuth 2.0 client."""

from spakky.core.application.application import SpakkyApplication

from spakky.plugins.oauth.client import OAuthClient
from spakky.plugins.oauth.config import OAuthConfig
from spakky.plugins.oauth.post_processor import OAuthStoreValidationPostProcessor


def initialize(app: SpakkyApplication) -> None:
    """Register the OAuth configuration and client service.

    Token and authorization-state stores are application-owned: register one
    ``IOAuthTokenStore`` and one ``IOAuthAuthorizationStateStore`` Pod.
    They are required only when a Pod injects ``OAuthClient``.
    """
    app.add(OAuthConfig)
    app.add(OAuthClient)
    app.add(OAuthStoreValidationPostProcessor)
