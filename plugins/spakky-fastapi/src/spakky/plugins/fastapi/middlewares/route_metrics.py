"""Request counts and response times of each route, kept in process memory.

The actuator's ``mappings`` endpoint reads them to show how a route has been
used since the application started. Nothing is sent anywhere.
"""

from collections.abc import Callable
from http import HTTPStatus
from time import perf_counter

from starlette.routing import BaseRoute, Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from spakky.core.common.mutability import Immutable

type RouteIdentity = int
type HttpMethod = str
type RequestCount = int
type ElapsedSeconds = float
type Clock = Callable[[], float]

HTTP_SCOPE = "http"
RESPONSE_START = "http.response.start"
ROUTE_SCOPE_KEY = "route"
"""Key under which FastAPI puts the matched route into the request scope."""


class RouteMetrics(Immutable):
    """What one method of one route has served so far."""

    method: HttpMethod
    requests: RequestCount
    server_errors: RequestCount
    """Responses with a 5xx status, including requests that raised."""
    total_seconds: ElapsedSeconds
    max_seconds: ElapsedSeconds

    @property
    def average_seconds(self) -> ElapsedSeconds:
        """Average response time of the requests served."""
        return self.total_seconds / self.requests

    def add(
        self, elapsed_seconds: ElapsedSeconds, server_error: bool
    ) -> "RouteMetrics":
        """Return the metrics with one more request."""
        return RouteMetrics(
            method=self.method,
            requests=self.requests + 1,
            server_errors=self.server_errors + (1 if server_error else 0),
            total_seconds=self.total_seconds + elapsed_seconds,
            max_seconds=max(self.max_seconds, elapsed_seconds),
        )


class RouteMetricsRegistry:
    """Metrics of every route of one FastAPI application, by route and method.

    A route is told apart by the route object FastAPI matched, not by its
    path: since FastAPI 0.137 a route of an included router keeps the path
    written on its own router, without the prefix it is included under.
    """

    __metrics: dict[tuple[RouteIdentity, HttpMethod], RouteMetrics]

    def __init__(self) -> None:
        """Start with no request recorded."""
        self.__metrics = {}

    def record(
        self,
        route: BaseRoute,
        method: HttpMethod,
        elapsed_seconds: ElapsedSeconds,
        server_error: bool,
    ) -> None:
        """Count one request a route served."""
        key = (id(route), method)
        current = self.__metrics.get(key)
        if current is None:
            current = RouteMetrics(
                method=method,
                requests=0,
                server_errors=0,
                total_seconds=0.0,
                max_seconds=0.0,
            )
        self.__metrics[key] = current.add(elapsed_seconds, server_error)

    def of(self, route: BaseRoute) -> tuple[RouteMetrics, ...]:
        """Return the metrics of each method of a route, ordered by method."""
        return tuple(
            metrics
            for (identity, _), metrics in sorted(self.__metrics.items())
            if identity == id(route)
        )


class RouteMetricsMiddleware:
    """ASGI middleware that counts the requests of each matched route.

    The route is read after the inner application returns, from the scope
    FastAPI's router filled in. A request that matched no route, or used a
    method its route does not serve, is not counted. A request whose handling raised counts as a server error and the
    exception goes on to the outer middleware.
    """

    __app: ASGIApp
    __registry: RouteMetricsRegistry
    __clock: Clock

    def __init__(
        self,
        app: ASGIApp,
        *,
        registry: RouteMetricsRegistry,
        clock: Clock = perf_counter,
    ) -> None:
        """Initialize the middleware.

        Args:
            app: The inner ASGI application.
            registry: Where the metrics are kept.
            clock: Monotonic clock in seconds.
        """
        self.__app = app
        self.__registry = registry
        self.__clock = clock

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Serve the request and count it under its route."""
        if scope["type"] != HTTP_SCOPE:
            await self.__app(scope, receive, send)
            return
        status = HTTPStatus.INTERNAL_SERVER_ERROR.value

        async def send_and_watch(message: Message) -> None:
            nonlocal status
            if message["type"] == RESPONSE_START:
                status = int(message["status"])
            await send(message)

        started_at = self.__clock()
        try:
            await self.__app(scope, receive, send_and_watch)
        except Exception:
            status = HTTPStatus.INTERNAL_SERVER_ERROR.value
            self.__record(scope, started_at, status)
            raise
        self.__record(scope, started_at, status)

    def __record(self, scope: Scope, started_at: float, status: int) -> None:
        route = scope.get(ROUTE_SCOPE_KEY)
        if not isinstance(route, BaseRoute):
            return
        method = str(scope["method"])
        # A method the route does not serve is answered 405 with the route still in the
        # scope; counting it would add a key for whatever method a client sends.
        if (
            isinstance(route, Route)
            and route.methods is not None
            and method not in route.methods
        ):
            return
        self.__registry.record(
            route,
            method,
            self.__clock() - started_at,
            status >= HTTPStatus.INTERNAL_SERVER_ERROR.value,
        )
