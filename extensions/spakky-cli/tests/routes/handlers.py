from datetime import timedelta

from spakky.event.stereotype.event_handler import EventHandler, on_event
from spakky.task.stereotype.schedule import schedule
from spakky.task.stereotype.task_handler import TaskHandler, task

from contracts import OrderPlaced


@EventHandler()
class OrderEventHandler:
    @on_event(OrderPlaced)
    async def confirm(self, event: OrderPlaced) -> None: ...


@TaskHandler()
class ReportTaskHandler:
    @task
    def build(self, day: str) -> None: ...

    @schedule(interval=timedelta(minutes=5))
    def refresh(self) -> None: ...
