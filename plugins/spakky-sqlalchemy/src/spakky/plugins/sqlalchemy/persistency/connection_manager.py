"""Connection managers for SQLAlchemy engines.

This module provides connection managers that handle SQLAlchemy engine lifecycle,
including proper disposal on application shutdown.
"""

from asyncio import locks
from typing import TypedDict, override

from spakky.core.pod.annotations.pod import Pod
from spakky.core.service.interfaces.service import IAsyncService

from spakky.plugins.sqlalchemy.common.config import SQLAlchemyConnectionConfig
from sqlalchemy import Engine, create_engine, make_url, select
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool, QueuePool, SingletonThreadPool


class PoolSizingArguments(TypedDict, total=False):
    """Pool sizing keyword arguments of the engine factories."""

    pool_size: int
    max_overflow: int
    pool_timeout: float


class PoolSizing:
    """Selects the pool sizing arguments the URL's default pool class accepts.

    ``create_engine()`` rejects a sizing argument that the selected pool class
    does not take. ``max_overflow`` and ``pool_timeout`` belong to ``QueuePool``
    only; ``pool_size`` belongs to ``QueuePool`` and ``SingletonThreadPool``.
    An in-memory SQLite URL selects ``SingletonThreadPool`` (pysqlite) or
    ``StaticPool`` (aiosqlite), so those URLs get fewer arguments.
    """

    @staticmethod
    def of(
        connection_string: str,
        config: SQLAlchemyConnectionConfig,
        *,
        asynchronous: bool,
    ) -> PoolSizingArguments:
        """Select the sizing arguments the URL's default pool class accepts.

        Args:
            connection_string: Database URL the engine is created with.
            config: Connection settings holding the pool sizing values.
            asynchronous: Whether the engine is created by ``create_async_engine``.

        Returns:
            Keyword arguments to pass to the engine factory.
        """
        url = make_url(connection_string)
        entrypoint = url.get_dialect()
        dialect_type = (
            entrypoint.get_async_dialect_cls(url)
            if asynchronous
            else entrypoint.get_dialect_cls(url)
        )
        pool_type = dialect_type().get_dialect_pool_class(url)
        if issubclass(pool_type, QueuePool):
            return PoolSizingArguments(
                pool_size=config.pool_size,
                max_overflow=config.pool_max_overflow,
                pool_timeout=config.pool_timeout,
            )
        if issubclass(pool_type, SingletonThreadPool):
            return PoolSizingArguments(pool_size=config.pool_size)
        return PoolSizingArguments()


@Pod()
class ConnectionManager:
    """Manages synchronous SQLAlchemy engine lifecycle."""

    _connection: Engine

    @property
    def connection(self) -> Engine:
        """Get the SQLAlchemy Engine instance."""
        return self._connection

    def __init__(self, config: SQLAlchemyConnectionConfig) -> None:
        """Create a synchronous SQLAlchemy engine from configuration."""
        connection_string = config.sync_connection_string or config.connection_string
        self._connection = create_engine(
            url=connection_string,
            echo=config.echo,
            echo_pool=config.echo_pool,
            pool_recycle=config.pool_recycle,
            pool_pre_ping=config.pool_pre_ping,
            **PoolSizing.of(connection_string, config, asynchronous=False),
        )

    def dispose(self) -> None:
        """Dispose the engine connection pool."""
        self._connection.dispose()


@Pod()
class AsyncConnectionManager(IAsyncService):
    """Manages asynchronous SQLAlchemy engine lifecycle.

    NullPool mode initializes the dialect before ApplicationContext startup
    completes, so concurrent loops cannot race its first-connect asyncio lock.
    Queue mode retains caller-owned disposal on the loop that owns connections;
    its lifecycle hooks intentionally do not open or dispose connections.
    """

    _connection: AsyncEngine
    _use_null_pool: bool

    @property
    def connection(self) -> AsyncEngine:
        """Get the async SQLAlchemy Engine instance."""
        return self._connection

    def __init__(self, config: SQLAlchemyConnectionConfig) -> None:
        """Create an asynchronous SQLAlchemy engine from configuration."""
        self._use_null_pool = config.async_pool_mode == "null"
        if self._use_null_pool:
            self._connection = create_async_engine(
                url=config.connection_string,
                echo=config.echo,
                echo_pool=config.echo_pool,
                poolclass=NullPool,
                pool_recycle=config.pool_recycle,
                pool_pre_ping=config.pool_pre_ping,
            )
            return
        self._connection = create_async_engine(
            url=config.connection_string,
            echo=config.echo,
            echo_pool=config.echo_pool,
            pool_recycle=config.pool_recycle,
            pool_pre_ping=config.pool_pre_ping,
            **PoolSizing.of(config.connection_string, config, asynchronous=True),
        )

    @override
    def set_stop_event(self, stop_event: locks.Event) -> None:
        """No polling loop: lifecycle hooks handle connection initialization."""

    @override
    async def start_async(self) -> None:
        """Initialize NullPool's dialect before multiple loops can use it."""
        if self._use_null_pool:
            async with self._connection.connect() as connection:
                await connection.execute(select(1))

    @override
    async def stop_async(self) -> None:
        """Dispose NullPool; QueuePool remains owned by its requesting loop."""
        if self._use_null_pool:
            await self.dispose()

    async def dispose(self) -> None:
        """Dispose the engine connection pool.

        Must be called from the same event loop where connections were used.
        """
        await self._connection.dispose()
