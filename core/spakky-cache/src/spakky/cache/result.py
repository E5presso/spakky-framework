"""Typed cache result contracts."""

from spakky.core.common.mutability import Immutable


class CacheHit[T](Immutable):
    """Cache lookup result for an existing entry."""

    value: T


class CacheMiss(Immutable):
    """Cache lookup result for a missing or expired entry."""


type CacheResult[T] = CacheHit[T] | CacheMiss
"""Cache lookup result type."""


class CacheMetricsSnapshot(Immutable):
    """Point-in-time cache backend metrics."""

    hits: int = 0
    misses: int = 0
    writes: int = 0
    deletes: int = 0
    clears: int = 0
    tag_evictions: int = 0
    stampede_waits: int = 0
