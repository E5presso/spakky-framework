"""Service sources the event-flow tests analyze. They are read as text, never imported."""

from pathlib import Path

CONTRACTS = """
from spakky.domain.models.event import AbstractIntegrationEvent


class OrderPaid(AbstractIntegrationEvent): ...


class OrderShipped(AbstractIntegrationEvent): ...


class ReceiptSent(AbstractIntegrationEvent): ...
"""

ORDER = """
from abc import ABC, abstractmethod
from typing import Self

from spakky.domain.models.event import AbstractDomainEvent
from spakky.event.event_publisher import IAsyncEventBus

from shop.contracts import OrderPaid


class OrderPlaced(AbstractDomainEvent): ...


class BaseOrder:
    def cancel(self) -> None:
        self.status = "cancelled"


class Order(BaseOrder):
    @classmethod
    def place(cls) -> Self:
        order = cls()
        order.add_event(OrderPlaced())
        return order

    def pay(self) -> None:
        self.add_event(self.paid())

    def paid(self) -> "OrderPaid | None":
        return OrderPaid()


class IOrderRepository(ABC):
    @abstractmethod
    async def get(self, order_id: int) -> Order: ...


@use_case
class PlaceOrderUseCase:
    def __init__(self, orders: IOrderRepository) -> None:
        self._orders = orders

    async def run(self, command: object) -> None:
        Order.place()


@use_case
class PayOrderUseCase:
    def __init__(self, *, orders: IOrderRepository, bus: IAsyncEventBus) -> None:
        self._orders = orders
        self._bus = bus
        self._retries = 3

    async def run(self, order_id: int) -> None:
        order = await self._orders.get(order_id)
        order.pay()
        order.cancel()


@use_case
class IdleUseCase:
    async def run(self) -> None:
        return None


@EventHandler()
class OrderHandler:
    def __init__(self, pay: PayOrderUseCase) -> None:
        self._pay = pay

    @on_event(OrderPlaced)
    async def pay(self, event: OrderPlaced) -> None:
        await self._pay.run(1)
        self.pay_again(event)

    def pay_again(self, event: OrderPlaced) -> None:
        self.pay_again(event)

    @on_fault(OrderPlaced)
    async def cancel(self, fault: object) -> None:
        return None

    @staticmethod
    def helper() -> None:
        return None
"""

SHIPPING = """
from abc import ABC, abstractmethod

from spakky.event.event_publisher import IAsyncEventBus

from shop.contracts import OrderPaid, OrderShipped, ReceiptSent


class ICarrier(ABC):
    @abstractmethod
    async def book(self, bus: IAsyncEventBus) -> None: ...


class LocalCarrier(ICarrier):
    async def book(self, bus: IAsyncEventBus) -> None:
        shipped = OrderShipped()
        await bus.send(shipped)


class Mailer:
    def send(self, body: str) -> None:
        return None


@event_handler
class ShippingHandler:
    def __init__(self, carrier: ICarrier, bus: IAsyncEventBus, mailer: Mailer) -> None:
        self._carrier = carrier
        self._bus = bus
        self._mailer = mailer

    @on_event(OrderPaid)
    async def ship(self, event: OrderPaid) -> None:
        await self._carrier.book(self._bus)
        self._mailer.send("shipped")
        unknown.call()

    @on_event(OrderShipped)
    async def receipt(self, event: OrderShipped) -> None:
        event_type = ReceiptSent if event else OrderShipped
        await self._bus.send(event_type())
        await self._bus.send()

    @on_event
    def ignored(self) -> None:
        return None
"""


def write_shop(root: Path) -> Path:
    """Write a three-file project under `root/shop` and return that directory."""
    shop = root / "shop"
    (shop / "order").mkdir(parents=True)
    (shop / "shipping").mkdir()
    (shop / "contracts.py").write_text(CONTRACTS, encoding="utf-8")
    (shop / "order" / "service.py").write_text(ORDER, encoding="utf-8")
    (shop / "shipping" / "service.py").write_text(SHIPPING, encoding="utf-8")
    return shop
