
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
