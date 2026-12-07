"""An invented "library" project the language-server tests analyze as text."""

from pathlib import Path

CONTRACTS = """
from spakky.domain.models.event import AbstractIntegrationEvent


class BookLent(AbstractIntegrationEvent): ...


class ReminderSent(AbstractIntegrationEvent): ...
"""

LENDING = """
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
"""

STEREOTYPES = """
from spakky.core.pod.annotations.pod import Pod
from spakky.core.stereotype.usecase import UseCase


class Gateway(Pod): ...


class PaymentGateway(Gateway): ...


class Workflow(UseCase): ...
"""

PAYMENTS = """
from abc import ABC

from spakky.core.pod.annotations.pod import Pod
from spakky.core.pod.annotations.primary import Primary as Preferred

from stereotypes import PaymentGateway, Workflow


class IPaymentGateway(ABC): ...


@PaymentGateway()
class CardGateway(IPaymentGateway): ...


@PaymentGateway(name="bank")
class BankGateway(IPaymentGateway): ...


class Receipt: ...


@Pod()
def paper_receipt() -> Receipt:
    return Receipt()


@Pod()
def mail_receipt() -> Receipt:
    return Receipt()


class ILedger(ABC): ...


@Preferred()
@Pod()
class PaperLedger(ILedger): ...


@Preferred()
@Pod()
class CloudLedger(ILedger): ...


@Workflow()
class PayFineWorkflow:
    def __init__(
        self, gateway: IPaymentGateway, receipt: Receipt, ledger: ILedger
    ) -> None: ...
"""

FINES = """
from stereotypes import Gateway


class IFineTable: ...


@Gateway()
class LocalFineTable(IFineTable): ...


@Gateway()
class RemoteFineTable(IFineTable): ...


@Gateway()
class FineCalculator:
    def __init__(self, table: IFineTable) -> None: ...
"""


def write_library(root: Path) -> Path:
    """Write the project under `root` and return `root`."""
    (root / "contracts.py").write_text(CONTRACTS, encoding="utf-8")
    (root / "lending.py").write_text(LENDING, encoding="utf-8")
    (root / "stereotypes.py").write_text(STEREOTYPES, encoding="utf-8")
    (root / "payments.py").write_text(PAYMENTS, encoding="utf-8")
    (root / "fines.py").write_text(FINES, encoding="utf-8")
    hidden = root / ".venv" / "lib"
    hidden.mkdir(parents=True, exist_ok=True)
    (hidden / "broken.py").write_text("def (:", encoding="utf-8")
    return root


def line_of(text: str, source: str = LENDING) -> int:
    """Return the 1-based line of `source` (`lending.py` by default) that contains `text`."""
    return next(
        number
        for number, line in enumerate(source.splitlines(), start=1)
        if text in line
    )
