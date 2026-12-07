from abc import ABC, abstractmethod

from spakky.core.pod.annotations.pod import Pod
from spakky.core.stereotype.usecase import UseCase
from spakky.event.event_publisher import IAsyncEventBus
from spakky.event.stereotype.event_handler import EventHandler
from spakky.saga import Fault, on_fault

from documents.events import DocumentRegistered


class IBlobStorage(ABC):
    @abstractmethod
    async def put(self, key: str, content: bytes) -> None: ...


@Pod()
class S3BlobStorage(IBlobStorage):
    async def put(self, key: str, content: bytes) -> None: ...


@Pod()
class DocumentArchive:
    def __init__(self, storage: IBlobStorage) -> None:
        self._storage = storage

    async def keep(self, document_id: str, content: bytes) -> None:
        await self._storage.put(document_id, content)


@UseCase()
class RegisterDocumentUseCase:
    def __init__(self, archive: DocumentArchive, bus: IAsyncEventBus) -> None:
        self._archive = archive
        self._bus = bus

    async def run(self, document_id: str, content: bytes) -> None:
        await self._archive.keep(document_id, content)
        await self._bus.send(DocumentRegistered(document_id=document_id))


@EventHandler()
class RegistrationUndoHandler:
    def __init__(self, storage: IBlobStorage) -> None:
        self._storage = storage

    @on_fault(DocumentRegistered)
    async def remove_stored_file(
        self, fault: Fault[DocumentRegistered]
    ) -> None: ...
