
from spakky.domain.models.event import AbstractIntegrationEvent


class BookLent(AbstractIntegrationEvent): ...


class ReminderSent(AbstractIntegrationEvent): ...
