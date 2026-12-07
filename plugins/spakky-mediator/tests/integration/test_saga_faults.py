"""With spakky-saga installed, a failed domain event handler produces a fault."""

import spakky.data
import spakky.saga
import spakky.tracing
from spakky.core.application.application import SpakkyApplication
from spakky.core.application.application_context import ApplicationContext
from spakky.core.common.mutability import immutable
from spakky.domain.models.event import AbstractDomainEvent
from spakky.event.event_dispatcher import IAsyncEventDispatcher, IEventDispatcher
from spakky.event.stereotype.event_handler import EventHandler, on_event
from spakky.saga import Fault, on_fault

import spakky.event
import spakky.plugins.mediator
from tests.integration.conftest import InMemoryAsyncTransaction, InMemoryTransaction


@immutable
class DocumentSubmitted(AbstractDomainEvent):
    """A user submitted a document for registration."""

    document_id: str


class ScannerOfflineError(Exception):
    """The virus scanner cannot be reached."""


def build_app(*pods: type[object]) -> SpakkyApplication:
    app = (
        SpakkyApplication(ApplicationContext())
        .add(InMemoryTransaction)
        .add(InMemoryAsyncTransaction)
        .load_plugins(
            include={
                spakky.event.PLUGIN_NAME,
                spakky.plugins.mediator.PLUGIN_NAME,
                spakky.data.PLUGIN_NAME,
                spakky.tracing.PLUGIN_NAME,
                spakky.saga.PLUGIN_NAME,
            }
        )
    )
    for pod in pods:
        app.add(pod)
    return app


async def test_async_domain_handler_fails_expect_fault_handler_called() -> None:
    """async 도메인 이벤트 핸들러가 실패하면 `@on_fault` 핸들러가 같은 프로세스에서 불린다."""
    seen: list[str] = []

    @EventHandler()
    class Scanner:
        @on_event(DocumentSubmitted)
        async def scan(self, event: DocumentSubmitted) -> None:
            raise ScannerOfflineError("scanner offline")

    @EventHandler()
    class Submission:
        @on_fault(DocumentSubmitted)
        async def withdraw(self, fault: Fault[DocumentSubmitted]) -> None:
            seen.append(f"{fault.event.document_id}:{fault.failures[0].exception_type}")

    app = build_app(Scanner, Submission)
    app.start()
    try:
        await app.container.get(IAsyncEventDispatcher).dispatch(
            DocumentSubmitted(document_id="doc-7")
        )
    finally:
        app.stop()

    assert seen == ["doc-7:ScannerOfflineError"]


def test_sync_domain_handler_fails_expect_fault_handler_called() -> None:
    """sync 도메인 이벤트 핸들러가 실패해도 `@on_fault` 핸들러가 불린다."""
    seen: list[str] = []

    @EventHandler()
    class Scanner:
        @on_event(DocumentSubmitted)
        def scan(self, event: DocumentSubmitted) -> None:
            raise ScannerOfflineError("scanner offline")

    @EventHandler()
    class Submission:
        @on_fault(DocumentSubmitted)
        def withdraw(self, fault: Fault[DocumentSubmitted]) -> None:
            seen.append(fault.event.document_id)

    app = build_app(Scanner, Submission)
    app.start()
    try:
        app.container.get(IEventDispatcher).dispatch(
            DocumentSubmitted(document_id="doc-7")
        )
    finally:
        app.stop()

    assert seen == ["doc-7"]
