from spakky.core.pod.annotations.pod import Pod
from spakky.event.event_publisher import IAsyncEventBus
from spakky.event.stereotype.event_handler import EventHandler, on_event

from documents.events import DocumentIndexed, InvoiceIssued, UsageRecorded
from storage.service import IBlobStorage


@Pod()
class InvoiceNumbering:
    def __init__(self, ledger: "Ledger") -> None:
        self._ledger = ledger


@Pod()
class Ledger:
    def __init__(self, numbering: InvoiceNumbering) -> None:
        self._numbering = numbering


@Pod()
class UsageMeter:
    def __init__(self, storage: IBlobStorage) -> None:
        self._storage = storage


@EventHandler()
class BillingHandler:
    def __init__(self, meter: UsageMeter, ledger: Ledger, bus: IAsyncEventBus) -> None:
        self._meter = meter
        self._ledger = ledger
        self._bus = bus

    @on_event(DocumentIndexed)
    async def record_usage(self, event: DocumentIndexed) -> None:
        await self._bus.send(UsageRecorded(document_id=event.document_id))

    @on_event(UsageRecorded)
    async def issue_invoice(self, event: UsageRecorded) -> None:
        await self._bus.send(InvoiceIssued(document_id=event.document_id))

    @on_event(InvoiceIssued)
    async def record_again(self, event: InvoiceIssued) -> None:
        await self._bus.send(UsageRecorded(document_id=event.document_id))
