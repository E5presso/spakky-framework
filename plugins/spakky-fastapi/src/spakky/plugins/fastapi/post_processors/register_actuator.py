"""Post-processor for registering actuator HTTP endpoints."""

from collections.abc import Awaitable, Callable, Mapping
from http import HTTPStatus
from inspect import getsourcefile, unwrap
from types import FunctionType, MethodType

from spakky.actuator.pods import ActuatorPodsService
from spakky.actuator.result import (
    ActuatorHealthResult,
    ActuatorInfoResult,
    ActuatorPodsResult,
    HealthStatus,
)
from spakky.actuator.service import ActuatorAggregationService
from spakky.core.pod.annotations.order import Order
from spakky.core.pod.annotations.pod import Pod
from spakky.core.pod.interfaces.aware.container_aware import IContainerAware
from spakky.core.pod.interfaces.container import IContainer
from spakky.core.pod.interfaces.post_processor import IPostProcessor
from typing import override

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.routing import RouteContext, iter_route_contexts
from starlette.routing import Route, WebSocketRoute
from spakky.plugins.fastapi.actuator import FastAPIActuatorConfig
from spakky.plugins.fastapi.middlewares.route_metrics import (
    RouteMetricsMiddleware,
    RouteMetricsRegistry,
)

HTTP_ROUTE_KIND = "http"
WEBSOCKET_ROUTE_KIND = "websocket"


@Order(0)
@Pod()
class RegisterActuatorPostProcessor(IPostProcessor, IContainerAware):
    """Register actuator endpoints when the actuator service is available."""

    __container: IContainer

    @override
    def set_container(self, container: IContainer) -> None:
        """Set the container used to resolve actuator dependencies."""
        self.__container = container

    @override
    def post_process(self, pod: object) -> object:
        """Register actuator routes on FastAPI instances."""
        if not isinstance(pod, FastAPI):
            return pod

        service = self.__container.get_or_none(ActuatorAggregationService)
        if service is None:
            return pod

        config = self.__container.get_or_none(FastAPIActuatorConfig)
        if config is None:
            config = FastAPIActuatorConfig()
        if not config.enabled:
            return pod

        self._register_routes(pod, service, config)
        return pod

    def _register_routes(
        self,
        fast_api: FastAPI,
        service: ActuatorAggregationService,
        config: FastAPIActuatorConfig,
    ) -> None:
        if config.health_enabled:
            self._add_health_route(
                fast_api,
                f"{config.base_path}/health",
                service.evaluate_health_async,
            )
        if config.readiness_enabled:
            self._add_health_route(
                fast_api,
                f"{config.base_path}/readiness",
                service.evaluate_readiness_async,
            )
        if config.liveness_enabled:
            self._add_health_route(
                fast_api,
                f"{config.base_path}/liveness",
                service.evaluate_liveness_async,
            )
        if config.info_enabled:
            self._add_info_route(
                fast_api,
                f"{config.base_path}/info",
                service.evaluate_info_async,
            )
        if config.pods_enabled:
            pods_service = self.__container.get_or_none(ActuatorPodsService)
            if pods_service is not None:
                self._add_pods_route(
                    fast_api,
                    f"{config.base_path}/pods",
                    pods_service.evaluate_pods,
                )
        if config.mappings_enabled:
            registry = RouteMetricsRegistry()
            fast_api.add_middleware(RouteMetricsMiddleware, registry=registry)
            self._add_mappings_route(
                fast_api,
                f"{config.base_path}/mappings",
                registry,
            )

    def _add_health_route(
        self,
        fast_api: FastAPI,
        path: str,
        evaluator: Callable[[], Awaitable[ActuatorHealthResult]],
    ) -> None:
        async def endpoint() -> JSONResponse:
            result = await evaluator()
            return self._health_response(result)

        fast_api.add_api_route(path=path, endpoint=endpoint, methods=["GET"])

    def _add_info_route(
        self,
        fast_api: FastAPI,
        path: str,
        evaluator: Callable[[], Awaitable[ActuatorInfoResult]],
    ) -> None:
        async def endpoint() -> dict[str, object]:
            result = await evaluator()
            return self._info_payload(result)

        fast_api.add_api_route(path=path, endpoint=endpoint, methods=["GET"])

    def _add_pods_route(
        self,
        fast_api: FastAPI,
        path: str,
        evaluator: Callable[[], ActuatorPodsResult],
    ) -> None:
        async def endpoint() -> dict[str, object]:
            return self._pods_payload(evaluator())

        fast_api.add_api_route(path=path, endpoint=endpoint, methods=["GET"])

    def _add_mappings_route(
        self,
        fast_api: FastAPI,
        path: str,
        registry: RouteMetricsRegistry,
    ) -> None:
        # Routes are read on each request: controllers register theirs after this.
        async def endpoint() -> dict[str, object]:
            return {
                "mappings": [
                    mapping
                    for context in iter_route_contexts(fast_api.routes)
                    if (mapping := self._route_payload(context, registry)) is not None
                ]
            }

        fast_api.add_api_route(path=path, endpoint=endpoint, methods=["GET"])

    def _pods_payload(self, result: ActuatorPodsResult) -> dict[str, object]:
        return {
            "pods": [
                {
                    "name": pod.name,
                    "module": pod.module,
                    "qualname": pod.qualname,
                    "scope": pod.scope.value,
                    "instantiated": pod.instantiated,
                    "elapsed_seconds": pod.elapsed_seconds,
                    "instantiation_count": pod.instantiation_count,
                    "dependencies": [
                        {
                            "parameter": dependency.parameter,
                            "pods": list(dependency.pods),
                        }
                        for dependency in pod.dependencies
                    ],
                }
                for pod in result.pods
            ]
        }

    def _route_payload(
        self, context: RouteContext, registry: RouteMetricsRegistry
    ) -> dict[str, object] | None:
        """Describe one route; None for a mount or another route without a handler.

        FastAPI 0.137 keeps included routers as they are, so `app.routes` is a
        tree. `iter_route_contexts` walks it the way FastAPI's OpenAPI
        generation does, and gives each route the path it is served under.
        """
        route = context.original_route
        if isinstance(route, Route):
            return {
                "kind": HTTP_ROUTE_KIND,
                "path": context.path,
                "methods": sorted(context.methods or ()),
                "name": context.name,
                "handler": self._handler_payload(route.endpoint),
                "metrics": [
                    {
                        "method": metrics.method,
                        "requests": metrics.requests,
                        "server_errors": metrics.server_errors,
                        "average_seconds": metrics.average_seconds,
                        "max_seconds": metrics.max_seconds,
                    }
                    for metrics in registry.of(route)
                ],
            }
        if isinstance(route, WebSocketRoute):
            # FastAPI copies a WebSocket route under its full path when its
            # router is included, so the route itself has what to show.
            return {
                "kind": WEBSOCKET_ROUTE_KIND,
                "path": route.path,
                "methods": [],
                "name": route.name,
                "handler": self._handler_payload(route.endpoint),
                "metrics": [],
            }
        return None

    def _handler_payload(
        # object: a route endpoint returns whatever its handler returns.
        self,
        endpoint: Callable[..., object],
    ) -> dict[str, object] | None:
        """Describe the function behind an endpoint; None when it is no function."""
        # Controller endpoints wrap the controller method with functools.wraps.
        handler: Callable[..., object] = unwrap(endpoint)
        if isinstance(handler, MethodType):
            handler = handler.__func__
        if not isinstance(handler, FunctionType):
            return None
        return {
            "module": handler.__module__,
            "qualname": handler.__qualname__,
            "file": getsourcefile(handler),
            "line": handler.__code__.co_firstlineno,
        }

    def _health_response(self, health_result: ActuatorHealthResult) -> JSONResponse:
        status_code = HTTPStatus.OK
        if health_result.status is HealthStatus.UNHEALTHY:
            status_code = HTTPStatus.SERVICE_UNAVAILABLE
        return JSONResponse(
            content=self._health_payload(health_result),
            status_code=status_code,
        )

    def _health_payload(self, result: ActuatorHealthResult) -> dict[str, object]:
        return {
            "endpoint": result.endpoint.value,
            "status": result.status.value,
            "components": [
                {
                    "name": component.name,
                    "status": component.status.value,
                    "required": component.required,
                    "details": self._mapping_payload(component.details),
                }
                for component in result.components
            ],
        }

    def _info_payload(self, result: ActuatorInfoResult) -> dict[str, object]:
        return {"info": self._mapping_payload(result.info)}

    def _mapping_payload(self, value: Mapping[str, object]) -> dict[str, object]:
        return {key: value[key] for key in sorted(value)}
