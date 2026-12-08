"""Error classes for the spakky-cache package."""

from abc import ABC

from spakky.core.common.error import AbstractSpakkyFrameworkError


class AbstractSpakkyCacheError(AbstractSpakkyFrameworkError, ABC):
    """Base class for cache-related errors."""

    ...


class InvalidCacheTTLError(AbstractSpakkyCacheError):
    """Raised when a cache entry is written with an invalid TTL."""

    message = "Cache TTL must be positive"


class CacheKeyGenerationError(AbstractSpakkyCacheError):
    """Raised when a cache annotation cannot produce a deterministic key."""

    message = "Cache key generation failed"


class CacheBackendCapabilityError(AbstractSpakkyCacheError):
    """Raised when a cache annotation requires a backend capability."""

    message = "Cache backend does not support the requested capability"


class CacheProviderUnavailableError(AbstractSpakkyCacheError):
    """Raised when a cache-annotated method has no cache backend.

    ``spakky-cache`` only defines the cache contract. The application starts
    without a backend as long as no method declares ``@cacheable`` or
    ``@cache_evict``; once one does, startup fails with this error unless a
    Pod implementing the required contract is registered.
    """

    message = "Cache annotation requires a cache backend provider"
    method: str
    provider_type: type

    def __init__(self, method: str, provider_type: type) -> None:
        """Keep the declaring method and the missing contract for diagnostics.

        Args:
            method: Fully qualified name of the cache-annotated method.
            provider_type: Cache contract no registered Pod implements.
        """
        self.method = method
        self.provider_type = provider_type
        super().__init__()
