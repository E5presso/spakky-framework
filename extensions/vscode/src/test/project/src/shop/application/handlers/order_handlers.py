"""What happens after an order is placed."""

from datetime import timedelta

from spakky.event.stereotype.event_handler import EventHandler, on_event
from spakky.task.stereotype.schedule import schedule
from spakky.task.stereotype.task_handler import TaskHandler, task

from shop.domain.events import OrderPlaced


@EventHandler()
class OrderEventHandler:
    """Reacts to the events of an order."""

    @on_event(OrderPlaced)
    async def send_receipt(self, event: OrderPlaced) -> None:
        """Mail the receipt of the order."""


@TaskHandler()
class ReportTaskHandler:
    """Builds the sales reports."""

    @task
    def build_daily_report(self, day: str) -> None:
        """Build the report of one day."""

    @schedule(interval=timedelta(minutes=5))
    def refresh_totals(self) -> None:
        """Refresh the totals of today."""
