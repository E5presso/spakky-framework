from abc import ABC

from spakky.core.common.error import AbstractSpakkyFrameworkError


class AbstractSpakkyPersistencyError(AbstractSpakkyFrameworkError, ABC):
    """Base error for persistency layer operations."""


class TransactionRollbackOnlyError(AbstractSpakkyPersistencyError):
    """Raised when a transaction marked rollback-only is asked to commit.

    A joined (``Propagation.JOIN``) inner scope that exits with an exception
    marks the whole physical transaction rollback-only. If the outermost scope
    then finishes normally, the transaction is rolled back instead of committed
    and this error is raised so the caller knows nothing was persisted.
    """

    message = "Transaction was marked rollback-only by an inner scope and has been rolled back."


class TransactionNotActiveError(AbstractSpakkyPersistencyError):
    """Raised when a transaction scope is closed while no scope is open."""

    message = "No transaction scope is active in the current context."


class TransactionAlreadyFinishedError(AbstractSpakkyPersistencyError):
    """Raised when a scope uses or exits a transaction that already finished.

    A child task or thread that joined (``Propagation.JOIN``) a transaction
    of its parent can outlive the parent's scope. Once the scope that opened
    the physical transaction has committed or rolled back, work done in the
    joined scope afterwards cannot be part of that transaction. Resources bound
    to the finished transaction (its session, its aggregate buffer) refuse to
    be used instead of handing out another transaction's resource, and the
    joined scope fails on exit instead of losing that work silently.
    """

    message = "The transaction of this scope has already finished."


class AggregateBufferNotOpenError(AbstractSpakkyPersistencyError):
    """Raised when a transaction buffer is closed that was never opened."""

    message = "No transaction buffer is open in the aggregate collector."


class TransactionSynchronizationNotOpenError(AbstractSpakkyPersistencyError):
    """Raised when after-commit work is used while no transaction is open."""

    message = "No transaction is open in the transaction synchronization."


class TransactionProviderUnavailableError(AbstractSpakkyPersistencyError):
    """Raised when a ``@Transactional`` method has no transaction provider.

    ``spakky-data`` only defines the transaction contract. The application
    starts without a provider as long as nothing is declared transactional;
    once a Pod declares a ``@Transactional`` method, startup fails with this
    error unless a Pod implementing the required contract is registered.
    """

    message = "@Transactional method requires a transaction provider"
    method: str
    provider_type: type

    def __init__(self, method: str, provider_type: type) -> None:
        """Keep the declaring method and the missing contract for diagnostics.

        Args:
            method: Fully qualified name of the ``@Transactional`` method.
            provider_type: Transaction contract no registered Pod implements.
        """
        self.method = method
        self.provider_type = provider_type
        super().__init__()
