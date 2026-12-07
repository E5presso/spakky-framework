
from abc import ABC
from typing import Annotated

from spakky.core.pod.annotations.pod import Pod
from spakky.core.pod.annotations.primary import Primary
from spakky.core.pod.annotations.qualifier import Qualifier
from spakky.core.stereotype.usecase import UseCase
from spakky.data.stereotype.repository import Repository
from spakky.event.event_publisher import IAsyncEventBus
from spakky.event.stereotype.event_handler import EventHandler, on_event

from contracts import BookLent, ReminderSent


class ILoanRepository(ABC): ...


@Repository()
class SqlLoanRepository(ILoanRepository): ...


@Primary()
@Repository()
class CachedLoanRepository(ILoanRepository): ...


class INotifier(ABC): ...


@Pod(name="email")
class EmailNotifier(INotifier): ...


@Pod(name="sms")
class SmsNotifier(INotifier): ...


class IClock(ABC): ...


class AuditLog: ...


@Pod()
def audit_log(loans: ILoanRepository) -> AuditLog:
    return AuditLog()


@UseCase()
class LendBookUseCase:
    def __init__(
        self,
        loans: ILoanRepository,
        notifier: INotifier,
        clock: IClock,
        bus: IAsyncEventBus,
        notifiers: list[INotifier],
        picked: Annotated[INotifier, Qualifier(lambda pod: pod.name == "sms")],
        sms: INotifier,
        audit: "AuditLog",
        later: IClock | None = None,
    ) -> None:
        self.bus = bus

    async def run(self) -> None:
        await self.bus.send(BookLent())


class BaseHandler:
    def __init__(self, lend: LendBookUseCase, bus: IAsyncEventBus) -> None:
        self.bus = bus


@EventHandler()
class ReminderHandler(BaseHandler):
    @on_event(BookLent)
    async def remind(self, event: BookLent) -> None:
        await self.bus.send(ReminderSent())

    @on_event(ReminderSent)
    async def lend_again(self, event: ReminderSent) -> None:
        await self.bus.send(BookLent())


@Pod()
class Shelf:
    def __init__(self, catalog: "Catalog") -> None: ...


@Pod()
class Catalog:
    def __init__(self, shelf: Shelf) -> None: ...
