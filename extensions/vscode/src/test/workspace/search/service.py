from abc import ABC, abstractmethod

from spakky.core.pod.annotations.pod import Pod
from spakky.event.event_publisher import IAsyncEventBus
from spakky.event.stereotype.event_handler import EventHandler, on_event

from documents.events import DocumentIndexed, DocumentRegistered
from storage.service import IBlobStorage


class ITextExtractor(ABC):
    @abstractmethod
    def extract(self, content: bytes) -> str: ...


@Pod()
class PdfTextExtractor(ITextExtractor):
    def extract(self, content: bytes) -> str: ...


@Pod()
class OcrTextExtractor(ITextExtractor):
    def extract(self, content: bytes) -> str: ...


@EventHandler()
class SearchIndexHandler:
    def __init__(
        self,
        storage: IBlobStorage,
        extractor: ITextExtractor,
        bus: IAsyncEventBus,
    ) -> None:
        self._storage = storage
        self._extractor = extractor
        self._bus = bus

    @on_event(DocumentRegistered)
    async def index(self, event: DocumentRegistered) -> None:
        await self._bus.send(DocumentIndexed(document_id=event.document_id))
