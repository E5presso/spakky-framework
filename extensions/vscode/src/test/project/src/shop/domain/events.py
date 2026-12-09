"""Events of the order domain."""

from spakky.domain.models.event import AbstractIntegrationEvent


class OrderPlaced(AbstractIntegrationEvent):
    """An order was accepted."""

    order_id: str
