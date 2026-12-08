"""cache backend가 없는 애플리케이션의 시작 동작을 검증한다."""

from collections.abc import Callable
from types import MethodType

import pytest

from spakky.cache import (
    CacheHit,
    CacheMiss,
    CacheProviderUnavailableError,
    CacheResult,
    ICache,
    cache_evict,
    cacheable,
)
from spakky.cache.aspects.cache_aspect import AsyncCacheAspect, CacheAspect
from spakky.cache.interfaces.cache import CacheTTL
from spakky.cache.main import initialize
from spakky.core.application.application import SpakkyApplication
from spakky.core.application.application_context import ApplicationContext
from spakky.core.pod.annotations.pod import Pod
from spakky.core.stereotype.usecase import UseCase


@Pod()
class InMemoryCache(ICache[object]):
    """프로세스 메모리에 값을 두는 cache backend."""

    def __init__(self) -> None:
        self._entries: dict[str, object] = {}

    def get(self, key: str) -> CacheResult[object]:
        if key not in self._entries:
            return CacheMiss()
        return CacheHit(value=self._entries[key])

    def set(self, key: str, value: object, *, ttl: CacheTTL = None) -> None:
        self._entries[key] = value

    def delete(self, key: str) -> bool:
        return self._entries.pop(key, None) is not None

    def clear(self) -> None:
        self._entries.clear()

    async def get_async(self, key: str) -> CacheResult[object]:
        return self.get(key)

    async def set_async(self, key: str, value: object, *, ttl: CacheTTL = None) -> None:
        self.set(key, value, ttl=ttl)

    async def delete_async(self, key: str) -> bool:
        return self.delete(key)

    async def clear_async(self) -> None:
        self.clear()


@UseCase()
class PlainUseCase:
    """cache 어노테이션을 쓰지 않는 유스케이스."""

    def execute(self) -> str:
        return "done"


@UseCase()
class CachedUseCase:
    """조회 결과를 cache에 두는 유스케이스."""

    def __init__(self) -> None:
        self.calls = 0

    @cacheable("product:{0}")
    def find(self, product_id: str) -> str:
        self.calls += 1
        return f"product-{product_id}"


@UseCase()
class AsyncEvictingUseCase:
    """변경 뒤 cache 항목을 지우는 비동기 유스케이스."""

    @cache_evict("product:{0}")
    async def rename(self, product_id: str) -> str:
        return product_id


class InstanceBoundMethod:
    """클래스에서 읽으면 자기 자신을, 인스턴스에서 읽으면 bound method를 돌려주는 descriptor."""

    def __init__(self, function: Callable[..., object]) -> None:
        self.function = function

    def __get__(self, instance: object, owner: type | None = None) -> object:
        if instance is None:
            return self
        return MethodType(self.function, instance)


@UseCase()
class DescriptorCachedUseCase:
    """@cacheable 메서드를 인스턴스에서만 bound method가 되는 descriptor로 감싼 유스케이스."""

    @InstanceBoundMethod
    @cacheable("product:{0}")
    def find(self, product_id: str) -> str:
        return f"product-{product_id}"


def test_cache_plugin_without_backend_and_declaration_expect_start() -> None:
    """backend도 cache 어노테이션도 없으면 Cache 플러그인만으로 시작한다."""
    application = SpakkyApplication(ApplicationContext())
    initialize(application)
    application.add(PlainUseCase).start()
    try:
        assert application.container.get(PlainUseCase).execute() == "done"
    finally:
        application.stop()


def test_cache_plugin_cacheable_without_backend_expect_startup_error() -> None:
    """@cacheable 선언이 있는데 backend가 없으면 시작 시점에 실패한다."""
    application = SpakkyApplication(ApplicationContext())
    initialize(application)
    application.add(CachedUseCase)
    with pytest.raises(CacheProviderUnavailableError) as raised:
        application.start()
    assert raised.value.provider_type is ICache
    assert raised.value.method == f"{CachedUseCase.__module__}.CachedUseCase.find"


def test_cache_plugin_async_cache_evict_without_backend_expect_startup_error() -> None:
    """비동기 @cache_evict 선언도 backend가 없으면 시작 시점에 실패한다."""
    application = SpakkyApplication(ApplicationContext())
    initialize(application)
    application.add(AsyncEvictingUseCase)
    with pytest.raises(CacheProviderUnavailableError) as raised:
        application.start()
    assert raised.value.provider_type is ICache
    assert raised.value.method == (
        f"{AsyncEvictingUseCase.__module__}.AsyncEvictingUseCase.rename"
    )


def test_cache_plugin_cacheable_with_backend_expect_second_call_cached() -> None:
    """backend Pod가 등록돼 있으면 시작하고 두 번째 호출은 cache 값을 돌려준다."""
    application = SpakkyApplication(ApplicationContext())
    initialize(application)
    application.add(InMemoryCache).add(CachedUseCase).start()
    try:
        usecase = application.container.get(CachedUseCase)
        assert usecase.find("1") == "product-1"
        assert usecase.find("1") == "product-1"
        assert usecase.calls == 1
    finally:
        application.stop()


def test_cache_aspect_without_backend_expect_provider_unavailable_error() -> None:
    """검증기를 거치지 않고 호출돼도 backend 없이 본문을 실행하지 않는다."""
    calls: list[str] = []

    @cacheable("key")
    def find() -> str:
        calls.append("executed")
        return "value"

    with pytest.raises(CacheProviderUnavailableError) as raised:
        CacheAspect(None).around(find)
    assert raised.value.provider_type is ICache
    assert calls == []


@pytest.mark.asyncio
async def test_async_cache_aspect_without_backend_expect_provider_unavailable_error() -> (
    None
):
    """비동기 Aspect도 backend 없이 본문을 실행하지 않는다."""
    calls: list[str] = []

    @cacheable("key")
    async def find() -> str:
        calls.append("executed")
        return "value"

    with pytest.raises(CacheProviderUnavailableError) as raised:
        await AsyncCacheAspect(None).around_async(find)
    assert raised.value.provider_type is ICache
    assert calls == []


def test_cache_plugin_cacheable_under_instance_bound_descriptor_without_backend_expect_startup_error() -> (
    None
):
    """@cacheable 메서드가 인스턴스에서만 bound method가 되는 descriptor 아래에 있어도 시작 시점에 실패한다."""
    application = SpakkyApplication(ApplicationContext())
    initialize(application)
    application.add(DescriptorCachedUseCase)
    with pytest.raises(CacheProviderUnavailableError) as raised:
        application.start()
    assert raised.value.provider_type is ICache
    assert raised.value.method == (
        f"{DescriptorCachedUseCase.__module__}.DescriptorCachedUseCase.find"
    )
