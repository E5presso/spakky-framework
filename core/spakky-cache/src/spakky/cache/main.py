"""Plugin initialization entry point."""

from spakky.core.application.application import SpakkyApplication

from spakky.cache.aspects.cache_aspect import AsyncCacheAspect, CacheAspect
from spakky.cache.post_processor import CacheProviderValidationPostProcessor


def initialize(app: SpakkyApplication) -> None:
    """Initialize the spakky-cache plugin.

    Args:
        app: The SpakkyApplication instance.
    """
    app.add(CacheAspect)
    app.add(AsyncCacheAspect)
    app.add(CacheProviderValidationPostProcessor)
