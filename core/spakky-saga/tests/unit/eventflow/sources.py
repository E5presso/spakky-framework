"""Service sources the event-flow tests analyze. They are read as text, never imported."""

from pathlib import Path

FILES = {
    "contracts/__init__.py": """
from .events import OrderPaid, OrderShipped
from .events import ReceiptSent as Receipt
""",
    "contracts/events.py": """
from spakky.domain.models.event import AbstractEvent, AbstractIntegrationEvent


class OrderPaid(AbstractIntegrationEvent): ...


class OrderShipped(AbstractIntegrationEvent): ...


class ReceiptSent(AbstractIntegrationEvent): ...


class Heartbeat(AbstractEvent): ...
""",
    "order/__init__.py": "",
    "order/domain.py": """
from typing import Self

from spakky.data.persistency.repository import IAsyncGenericRepository
from spakky.domain.models.event import AbstractDomainEvent

import shop.contracts as contracts


class OrderPlaced(AbstractDomainEvent): ...


class OrderCancelled(OrderPlaced): ...


class BaseOrder:
    def cancel(self) -> None:
        self.add_event(OrderCancelled())


class Order(BaseOrder):
    @classmethod
    def place(cls) -> Self:
        order = cls()
        order.add_event(OrderPlaced())
        return order

    def pay(self) -> None:
        self.add_event(self.paid)

    @property
    def paid(self) -> "contracts.OrderPaid | None":
        return contracts.OrderPaid()

    def cancel(self) -> None:
        super().cancel()


class IOrderRepository(IAsyncGenericRepository[Order, int]): ...


class Box[ItemT]:
    def __init__(self, item: ItemT) -> None:
        self.item = item

    def open(self) -> ItemT:
        return self.item
""",
    "order/service.py": """
from spakky.core.stereotype.usecase import use_case
from spakky.event.stereotype.event_handler import EventHandler, on_event as subscribe

from .domain import Box, IOrderRepository, Order, OrderCancelled, OrderPlaced
from ..saga import on_fault


def place_order() -> Order:
    return Order.place()


@use_case
class PlaceOrderUseCase:
    async def run(self, command: object) -> None:
        place_order()


@use_case
class PayOrderUseCase:
    def __init__(self, *, orders: IOrderRepository) -> None:
        self._orders = orders
        self._retries = 3

    async def run(self, order_id: int) -> None:
        order = await self._orders.get(order_id)
        order.pay()


@use_case
class CancelOrdersUseCase:
    def __init__(self, orders: IOrderRepository) -> None:
        self._orders = orders

    async def run(self, box: Box[Order]) -> None:
        for order in await self._orders.range([1, 2]):
            order.cancel()
        box.open().cancel()


@use_case
class IdleUseCase:
    async def run(self) -> None:
        return None


@EventHandler()
class OrderHandler:
    def __init__(self, pay: PayOrderUseCase, cancel: CancelOrdersUseCase) -> None:
        self._pay = pay
        self._cancel = cancel

    @subscribe(OrderPlaced)
    async def pay(self, event: OrderPlaced) -> None:
        await self._pay.run(1)
        self.again(event)

    def again(self, event: OrderPlaced) -> None:
        self.again(event)

    @on_fault(OrderPlaced)
    async def cancel(self, fault: object) -> None:
        await self._cancel.run(Box(Order()))

    @on_event
    def ignored(self) -> None:
        return None

    @subscribe(make_event())
    def unreadable(self) -> None:
        return None
""",
    "saga.py": """
def on_fault(event_type):
    return lambda method: method
""",
    "shipping/service.py": """
from abc import ABC, abstractmethod

from spakky.event.event_publisher import IAsyncEventBus, IAsyncEventPublisher
from spakky.event.stereotype.event_handler import event_handler, on_event

from shop.contracts import OrderPaid, OrderShipped, Receipt
from shop.contracts.events import Heartbeat


class ICarrier(ABC):
    @abstractmethod
    async def book(self, bus: IAsyncEventBus) -> None: ...


class LocalCarrier(ICarrier):
    async def book(self, bus: IAsyncEventBus) -> None:
        shipped = OrderShipped()
        await bus.send(shipped)


class Mailer:
    bus: IAsyncEventBus

    def send(self, body: str) -> None:
        return None


@event_handler
class ShippingHandler:
    def __init__(
        self, carrier: ICarrier, publisher: IAsyncEventPublisher, mailer: Mailer
    ) -> None:
        self._carrier = carrier
        self._publisher = publisher
        self._mailer = mailer
        self._bus: IAsyncEventBus = mailer.bus

    @on_event(OrderPaid)
    async def ship(self, event: OrderPaid) -> None:
        await self._carrier.book(self._bus)
        self._mailer.send("shipped")
        unknown.call()

    @on_event(OrderShipped)
    async def receipt(self, event: OrderShipped) -> None:
        event_type: type[Receipt] | type[Heartbeat] = Receipt if event else Heartbeat
        await self._mailer.bus.send(event_type())
        await self._publisher.publish(load_event())
        await self._bus.send()
""",
}


def write_shop(root: Path) -> Path:
    """Write the sample project under `root/shop` and return that directory."""
    shop = root / "shop"
    for name, content in FILES.items():
        target = shop / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    return shop
