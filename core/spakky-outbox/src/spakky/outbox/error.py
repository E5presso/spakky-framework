"""Outbox error classes."""

from abc import ABC

from spakky.core.common.error import AbstractSpakkyFrameworkError


class AbstractSpakkyOutboxError(AbstractSpakkyFrameworkError, ABC):
    """Base exception for Spakky Outbox errors."""

    ...


class OutboxProviderUnavailableError(AbstractSpakkyOutboxError):
    """Raised at startup when the outbox lacks a storage or transport provider.

    ``spakky-outbox`` only defines the storage contracts and relays to the
    transport contracts of ``spakky-event``. Loading the plugin replaces the
    event bus and starts the relay, which store, read and send the outbox, so
    the application cannot start without a storage provider (for example the
    one ``spakky-sqlalchemy[outbox]`` contributes) and a transport provider
    (for example ``spakky-rabbitmq`` or ``spakky-kafka``).
    """

    message = "Outbox requires storage and transport providers"

    provider_types: tuple[type, ...]
    """Storage and transport contracts that no registered Pod implements."""

    def __init__(self, provider_types: tuple[type, ...]) -> None:
        """Keep the missing contracts for diagnostics.

        Args:
            provider_types: Storage and transport contracts that no registered
                Pod implements.
        """
        self.provider_types = provider_types
        super().__init__()
