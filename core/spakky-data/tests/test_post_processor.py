"""transaction provider가 없는 애플리케이션의 시작 동작을 검증한다."""

from collections.abc import Callable
from types import MethodType
from typing import override

import pytest
from spakky.core.application.application import SpakkyApplication
from spakky.core.application.application_context import ApplicationContext
from spakky.core.pod.annotations.pod import Pod
from spakky.core.stereotype.usecase import UseCase

from spakky.data.aspects.transactional import (
    AsyncTransactionalAspect,
    TransactionalAspect,
    transactional,
)
from spakky.data.main import initialize
from spakky.data.persistency.aggregate_collector import AggregateCollector
from spakky.data.persistency.error import TransactionProviderUnavailableError
from spakky.data.persistency.transaction import (
    AbstractAsyncTransaction,
    AbstractTransaction,
)
from spakky.data.persistency.transaction_synchronization import (
    TransactionSynchronization,
)


@Pod()
class InMemoryTransaction(AbstractTransaction):
    """동기 transaction 계약만 구현한 provider."""

    @override
    def initialize(self) -> None:
        return

    @override
    def commit(self) -> None:
        return

    @override
    def rollback(self) -> None:
        return

    @override
    def dispose(self) -> None:
        return


@UseCase()
class PlainUseCase:
    """transaction을 선언하지 않은 유스케이스."""

    def execute(self) -> str:
        return "done"


@UseCase()
class SyncTransactionalUseCase:
    """동기 transaction을 선언한 유스케이스."""

    @transactional
    def execute(self) -> str:
        return "saved"


@UseCase()
class AsyncTransactionalUseCase:
    """비동기 transaction을 선언한 유스케이스."""

    @transactional
    async def execute(self) -> str:
        return "saved"


class InstanceBoundMethod:
    """클래스에서 읽으면 자기 자신을, 인스턴스에서 읽으면 bound method를 돌려주는 descriptor."""

    def __init__(self, function: Callable[..., object]) -> None:
        self.function = function

    def __get__(self, instance: object, owner: type | None = None) -> object:
        if instance is None:
            return self
        return MethodType(self.function, instance)


@UseCase()
class DescriptorTransactionalUseCase:
    """@Transactional 메서드를 인스턴스에서만 bound method가 되는 descriptor로 감싼 유스케이스."""

    @InstanceBoundMethod
    @transactional
    def execute(self) -> str:
        return "saved"


def test_data_plugin_without_provider_and_declaration_expect_start(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """provider도 @Transactional 선언도 없으면 Data 플러그인만으로 시작한다."""
    monkeypatch.delenv("SPAKKY_DATA__SUPPORT_ASYNC_MODE", raising=False)
    application = SpakkyApplication(ApplicationContext())
    initialize(application)
    application.add(PlainUseCase).start()
    try:
        assert application.container.get(PlainUseCase).execute() == "done"
    finally:
        application.stop()


def test_data_plugin_sync_declaration_without_provider_expect_startup_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """동기 @Transactional 선언이 있는데 provider가 없으면 시작 시점에 실패한다."""
    monkeypatch.delenv("SPAKKY_DATA__SUPPORT_ASYNC_MODE", raising=False)
    application = SpakkyApplication(ApplicationContext())
    initialize(application)
    application.add(SyncTransactionalUseCase)
    with pytest.raises(TransactionProviderUnavailableError) as raised:
        application.start()
    assert raised.value.provider_type is AbstractTransaction
    assert raised.value.method == (
        f"{SyncTransactionalUseCase.__module__}.SyncTransactionalUseCase.execute"
    )


def test_data_plugin_async_declaration_with_sync_provider_only_expect_startup_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """비동기 Aspect가 등록됐는데 비동기 provider가 없으면 그 계약을 담아 실패한다."""
    monkeypatch.setenv("SPAKKY_DATA__SUPPORT_ASYNC_MODE", "true")
    application = SpakkyApplication(ApplicationContext())
    initialize(application)
    application.add(InMemoryTransaction).add(AsyncTransactionalUseCase)
    with pytest.raises(TransactionProviderUnavailableError) as raised:
        application.start()
    assert raised.value.provider_type is AbstractAsyncTransaction
    assert raised.value.method == (
        f"{AsyncTransactionalUseCase.__module__}.AsyncTransactionalUseCase.execute"
    )


def test_data_plugin_async_declaration_with_async_mode_disabled_expect_start(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """비동기 Aspect를 등록하지 않는 설정에서는 비동기 선언이 provider를 요구하지 않는다."""
    monkeypatch.setenv("SPAKKY_DATA__SUPPORT_ASYNC_MODE", "false")
    application = SpakkyApplication(ApplicationContext())
    initialize(application)
    application.add(AsyncTransactionalUseCase).start()
    try:
        assert application.container.contains(AsyncTransactionalAspect) is False
    finally:
        application.stop()


def test_transactional_aspect_without_provider_expect_provider_unavailable_error() -> (
    None
):
    """검증기를 거치지 않고 호출돼도 본문을 transaction 없이 실행하지 않는다."""
    calls: list[str] = []

    @transactional
    def execute() -> None:
        calls.append("executed")

    aspect = TransactionalAspect(
        None, AggregateCollector(), TransactionSynchronization()
    )
    with pytest.raises(TransactionProviderUnavailableError) as raised:
        aspect.around(execute)
    assert raised.value.provider_type is AbstractTransaction
    assert calls == []


@pytest.mark.asyncio
async def test_async_transactional_aspect_without_provider_expect_provider_unavailable_error() -> (
    None
):
    """비동기 Aspect도 provider 없이 본문을 실행하지 않는다."""
    calls: list[str] = []

    @transactional
    async def execute() -> None:
        calls.append("executed")

    aspect = AsyncTransactionalAspect(
        None, AggregateCollector(), TransactionSynchronization()
    )
    with pytest.raises(TransactionProviderUnavailableError) as raised:
        await aspect.around_async(execute)
    assert raised.value.provider_type is AbstractAsyncTransaction
    assert calls == []


def test_data_plugin_declaration_under_instance_bound_descriptor_without_provider_expect_startup_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """@Transactional 메서드가 인스턴스에서만 bound method가 되는 descriptor 아래에 있어도 시작 시점에 실패한다."""
    monkeypatch.delenv("SPAKKY_DATA__SUPPORT_ASYNC_MODE", raising=False)
    application = SpakkyApplication(ApplicationContext())
    initialize(application)
    application.add(DescriptorTransactionalUseCase)
    with pytest.raises(TransactionProviderUnavailableError) as raised:
        application.start()
    assert raised.value.provider_type is AbstractTransaction
    assert raised.value.method == (
        f"{DescriptorTransactionalUseCase.__module__}"
        ".DescriptorTransactionalUseCase.execute"
    )
