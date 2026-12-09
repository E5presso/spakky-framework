"""Tests for the actuator endpoints an editor reads while the application runs."""

from collections.abc import Iterator
from http import HTTPStatus
from typing import Any, cast
from unittest.mock import Mock

import pytest
from fastapi import FastAPI, WebSocket
from fastapi.testclient import TestClient
from pytest import MonkeyPatch
from starlette.routing import Mount, Route
from starlette.types import Message, Receive, Scope, Send

from spakky.actuator.pods import ActuatorPodsService
from spakky.actuator.service import ActuatorAggregationService
from spakky.core.application.application import SpakkyApplication
from spakky.core.application.application_context import ApplicationContext
from spakky.core.application.plugin import Plugin
from spakky.core.pod.interfaces.container import IContainer
from spakky.plugins.fastapi.actuator import FastAPIActuatorConfig
from spakky.plugins.fastapi.middlewares.route_metrics import (
    RouteMetricsMiddleware,
    RouteMetricsRegistry,
)
from spakky.plugins.fastapi.post_processors.register_actuator import (
    RegisterActuatorPostProcessor,
)

import spakky.plugins.fastapi
from tests import apps
from tests.apps.dummy import DummyController

ACTUATOR_PLUGIN_NAME = Plugin(name="spakky-actuator")
PODS_ENABLED = "SPAKKY_FASTAPI_ACTUATOR_PODS_ENABLED"
MAPPINGS_ENABLED = "SPAKKY_FASTAPI_ACTUATOR_MAPPINGS_ENABLED"


def _start_app() -> FastAPI:
    app = (
        SpakkyApplication(ApplicationContext())
        .load_plugins(
            include={
                ACTUATOR_PLUGIN_NAME,
                spakky.plugins.fastapi.PLUGIN_NAME,
            }
        )
        .scan(apps)
    )
    app.start()
    return app.container.get(type_=FastAPI)


# Any: a decoded JSON object of the mappings endpoint.
def _mapping(mappings: list[dict[str, Any]], path: str) -> dict[str, Any]:
    return next(mapping for mapping in mappings if mapping["path"] == path)


def test_live_endpoints_by_default_expect_not_registered() -> None:
    """설정하지 않으면 pods와 mappings 경로는 열리지 않는다."""
    api = _start_app()

    with TestClient(api) as client:
        pods = client.get("/actuator/pods")
        mappings = client.get("/actuator/mappings")

    assert pods.status_code == HTTPStatus.NOT_FOUND
    assert mappings.status_code == HTTPStatus.NOT_FOUND


def test_pods_endpoint_enabled_expect_instantiation_and_injections(
    monkeypatch: MonkeyPatch,
) -> None:
    """pods를 켜면 실행 중인 컨테이너의 Pod와 주입 관계를 낸다."""
    monkeypatch.setenv(PODS_ENABLED, "true")
    api = _start_app()

    with TestClient(api) as client:
        response = client.get("/actuator/pods")

    assert response.status_code == HTTPStatus.OK
    pods = {pod["name"]: pod for pod in response.json()["pods"]}
    service = pods["actuator_aggregation_service"]
    assert service["module"] == "spakky.actuator.service"
    assert service["qualname"] == "ActuatorAggregationService"
    assert service["scope"] == "singleton"
    assert service["instantiated"] is True
    assert service["elapsed_seconds"] >= 0
    assert service["instantiation_count"] == 1
    assert service["dependencies"][0] == {
        "parameter": "registry",
        "pods": ["actuator_extension_registry"],
    }


def test_pods_endpoint_without_pods_service_expect_not_registered() -> None:
    """ActuatorPodsService가 없는 컨테이너에서는 pods 경로를 만들지 않는다."""
    config = FastAPIActuatorConfig()
    config.pods_enabled = True
    service = Mock(spec=ActuatorAggregationService)

    def get_or_none(pod_type: type[object]) -> object | None:
        if pod_type is ActuatorAggregationService:
            return service
        if pod_type is FastAPIActuatorConfig:
            return config
        return None

    container = Mock(spec=IContainer)
    container.get_or_none.side_effect = get_or_none
    processor = RegisterActuatorPostProcessor()
    processor.set_container(cast(IContainer, container))
    api = FastAPI()

    processor.post_process(api)

    with TestClient(api) as client:
        assert client.get("/actuator/pods").status_code == HTTPStatus.NOT_FOUND
    assert container.get_or_none.call_args_list[-1].args == (ActuatorPodsService,)


def test_mappings_endpoint_enabled_expect_handler_and_metrics(
    monkeypatch: MonkeyPatch,
) -> None:
    """mappings를 켜면 등록된 라우트와 핸들러, 요청 수를 낸다."""
    monkeypatch.setenv(MAPPINGS_ENABLED, "true")
    api = _start_app()

    with TestClient(api) as client:
        client.get("/dummy")
        client.get("/dummy")
        client.get("/not-a-route")
        response = client.get("/actuator/mappings")

    assert response.status_code == HTTPStatus.OK
    mappings = response.json()["mappings"]
    dummy = _mapping(mappings, "/dummy")
    assert dummy["kind"] == "http"
    assert dummy["methods"] == ["GET", "POST"] or dummy["methods"] == ["GET"]
    handler = cast(dict[str, object], dummy["handler"])
    assert handler["module"] == DummyController.__module__
    assert handler["qualname"] in {
        "DummyController.get_dummy",
        "DummyController.post_dummy",
    }
    assert str(handler["file"]).endswith("dummy.py")
    assert isinstance(handler["line"], int)
    get_metrics = next(
        metrics
        for metrics in cast(list[dict[str, object]], dummy["metrics"])
        if metrics["method"] == "GET"
    )
    assert get_metrics["requests"] == 2
    assert get_metrics["server_errors"] == 0
    assert cast(float, get_metrics["max_seconds"]) >= cast(
        float, get_metrics["average_seconds"]
    )
    assert all(mapping["path"] != "/not-a-route" for mapping in mappings)


def test_mappings_endpoint_failing_route_expect_server_error_counted(
    monkeypatch: MonkeyPatch,
) -> None:
    """처리 중 예외가 난 요청은 5xx로 센다."""
    monkeypatch.setenv(MAPPINGS_ENABLED, "true")
    api = _start_app()

    with TestClient(api, raise_server_exceptions=False) as client:
        client.get("/dummy/error")
        response = client.get("/actuator/mappings")

    error = _mapping(response.json()["mappings"], "/dummy/error")
    assert error["metrics"][0]["requests"] == 1
    assert error["metrics"][0]["server_errors"] == 1


def test_mappings_endpoint_websocket_expect_listed_without_metrics(
    monkeypatch: MonkeyPatch,
) -> None:
    """WebSocket 라우트는 요청 지표 없이 경로와 핸들러만 낸다."""
    monkeypatch.setenv(MAPPINGS_ENABLED, "true")
    api = _start_app()

    with TestClient(api) as client:
        response = client.get("/actuator/mappings")

    websocket = _mapping(response.json()["mappings"], "/dummy/ws")
    assert websocket["kind"] == "websocket"
    assert websocket["methods"] == []
    assert websocket["metrics"] == []
    assert websocket["handler"]["qualname"].startswith("DummyController.")


def _processor_with_mappings() -> RegisterActuatorPostProcessor:
    config = FastAPIActuatorConfig()
    config.mappings_enabled = True
    service = Mock(spec=ActuatorAggregationService)

    def get_or_none(pod_type: type[object]) -> object | None:
        if pod_type is ActuatorAggregationService:
            return service
        if pod_type is FastAPIActuatorConfig:
            return config
        return None

    container = Mock(spec=IContainer)
    container.get_or_none.side_effect = get_or_none
    processor = RegisterActuatorPostProcessor()
    processor.set_container(cast(IContainer, container))
    return processor


class _CallableEndpoint:
    """Endpoint that is an object, not a function."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b""})


def test_mappings_endpoint_mount_and_object_endpoint_expect_no_handler() -> None:
    """마운트는 목록에서 빠지고, 함수가 아닌 엔드포인트는 핸들러 없이 나온다."""
    api = FastAPI()
    api.router.routes.append(Route("/object", _CallableEndpoint()))
    api.router.routes.append(Mount("/static", app=_CallableEndpoint()))
    _processor_with_mappings().post_process(api)

    with TestClient(api) as client:
        mappings = client.get("/actuator/mappings").json()["mappings"]

    assert _mapping(mappings, "/object")["handler"] is None
    assert all(mapping["path"] != "/static" for mapping in mappings)


def test_mappings_endpoint_bound_method_expect_function_handler() -> None:
    """메서드를 바로 엔드포인트로 쓰면 그 메서드의 함수로 핸들러를 낸다."""

    class Greeter:
        async def greet(self, websocket: WebSocket) -> None:
            await websocket.close()

    api = FastAPI()
    api.add_api_websocket_route("/greet", Greeter().greet)
    _processor_with_mappings().post_process(api)

    with TestClient(api) as client:
        mappings = client.get("/actuator/mappings").json()["mappings"]

    handler = _mapping(mappings, "/greet")["handler"]
    assert handler["qualname"].endswith("Greeter.greet")


class _ScriptedApp:
    """Inner ASGI app that marks the matched route and answers with a status."""

    def __init__(self, route: object, status: int | None) -> None:
        self.route = route
        self.status = status

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        scope["route"] = self.route
        if self.status is None:
            raise RuntimeError("handler failed")
        await send({"type": "http.response.start", "status": self.status})


def _ticks(*values: float) -> Iterator[float]:
    return iter(values)


async def _receive() -> Message:
    return {"type": "http.request"}


async def _send(message: Message) -> None:
    return None


async def test_route_metrics_middleware_expect_average_and_max_from_clock() -> None:
    """미들웨어는 주입한 시계로 평균과 최대 응답 시간을 잰다."""
    registry = RouteMetricsRegistry()
    ticks = _ticks(0.0, 0.1, 1.0, 1.3)
    route = Route("/items", lambda: None)
    middleware = RouteMetricsMiddleware(
        _ScriptedApp(route, 200), registry=registry, clock=lambda: next(ticks)
    )

    for _ in range(2):
        await middleware({"type": "http", "method": "GET"}, _receive, _send)

    (metrics,) = registry.of(route)
    assert metrics.requests == 2
    assert metrics.server_errors == 0
    assert metrics.average_seconds == pytest.approx(0.2)
    assert metrics.max_seconds == pytest.approx(0.3)


async def test_route_metrics_middleware_5xx_status_expect_server_error() -> None:
    """5xx 응답은 서버 오류로 센다."""
    registry = RouteMetricsRegistry()
    route = Route("/items", lambda: None, methods=["POST"])
    middleware = RouteMetricsMiddleware(_ScriptedApp(route, 503), registry=registry)

    await middleware({"type": "http", "method": "POST"}, _receive, _send)

    assert registry.of(route)[0].server_errors == 1


async def test_route_metrics_middleware_raising_app_expect_counted_and_reraised() -> (
    None
):
    """처리 중 예외가 나면 서버 오류로 세고 예외를 그대로 올린다."""
    registry = RouteMetricsRegistry()
    route = Route("/items", lambda: None)
    middleware = RouteMetricsMiddleware(_ScriptedApp(route, None), registry=registry)

    with pytest.raises(RuntimeError):
        await middleware({"type": "http", "method": "GET"}, _receive, _send)

    assert registry.of(route)[0].server_errors == 1


async def test_route_metrics_middleware_method_the_route_does_not_serve_expect_not_counted() -> (
    None
):
    """라우트가 받지 않는 메서드의 요청(405)은 세지 않아, 클라이언트가 보낸 메서드마다 키가 생기지 않는다."""
    registry = RouteMetricsRegistry()
    route = Route("/items", lambda: None, methods=["GET"])
    middleware = RouteMetricsMiddleware(_ScriptedApp(route, 405), registry=registry)

    for method in ("FOO", "DELETE"):
        await middleware({"type": "http", "method": method}, _receive, _send)
    await middleware({"type": "http", "method": "GET"}, _receive, _send)

    assert [metrics.method for metrics in registry.of(route)] == ["GET"]


async def test_route_metrics_app_unsupported_method_expect_only_served_methods_listed() -> (
    None
):
    """실제 FastAPI 앱에서 GET 전용 경로에 다른 메서드를 보내도 지표에는 GET만 남는다."""
    registry = RouteMetricsRegistry()
    app = FastAPI()

    @app.get("/only-get")
    async def only_get() -> dict[str, str]:
        return {}

    app.add_middleware(RouteMetricsMiddleware, registry=registry)
    with TestClient(app) as client:
        assert (
            client.request("FOO", "/only-get").status_code
            == HTTPStatus.METHOD_NOT_ALLOWED
        )
        assert client.delete("/only-get").status_code == HTTPStatus.METHOD_NOT_ALLOWED
        assert client.get("/only-get").status_code == HTTPStatus.OK

    route = next(
        route
        for route in app.routes
        if isinstance(route, Route) and route.path == "/only-get"
    )
    assert [metrics.method for metrics in registry.of(route)] == ["GET"]


async def test_route_metrics_middleware_non_http_scope_expect_not_counted() -> None:
    """HTTP가 아닌 요청(lifespan 등)은 세지 않고 그대로 넘긴다."""
    registry = RouteMetricsRegistry()
    calls: list[str] = []

    async def inner(scope: Scope, receive: Receive, send: Send) -> None:
        calls.append(scope["type"])

    middleware = RouteMetricsMiddleware(inner, registry=registry)

    await middleware({"type": "lifespan"}, _receive, _send)

    assert calls == ["lifespan"]
    assert registry.of(Route("/items", lambda: None)) == ()
