"""Mutable과 Immutable 타입의 핸들러 인자를 요청 본문으로 받는지 검증한다."""

from collections.abc import AsyncIterator, Generator
from inspect import Parameter, Signature, signature
from typing import Annotated, Any, get_args

import pytest
from fastapi import Body, Depends, FastAPI, Query
from fastapi.testclient import TestClient
from spakky.core.application.application import SpakkyApplication
from spakky.core.application.application_context import ApplicationContext
from spakky.core.common.mutability import Immutable, Mutable

import spakky.plugins.fastapi
from spakky.plugins.fastapi.body import ModelBodyParameters
from spakky.plugins.fastapi.routes import get, post, sse
from spakky.plugins.fastapi.routes.route import HTTPMethod
from spakky.plugins.fastapi.stereotypes.api_controller import ApiController
from tests.unresolvable_annotation_app import Refund, RefundController


class PlaceOrder(Immutable):
    """주문 생성 요청."""

    product: str
    quantity: int = 1


class Note(Mutable):
    """주문에 붙이는 메모."""

    text: str


def current_user() -> str:
    """요청한 사용자를 돌려주는 의존성."""
    return "user-1"


@ApiController("/orders")
class OrderController:
    """본문 추론을 확인하는 컨트롤러."""

    @post("")
    async def place(self, command: PlaceOrder) -> dict[str, Any]:
        return {"product": command.product, "quantity": command.quantity}

    @post("/optional")
    async def place_optional(self, command: PlaceOrder | None = None) -> dict[str, Any]:
        return {"given": command is not None}

    @post("/with-note")
    async def place_with_note(self, command: PlaceOrder, note: Note) -> dict[str, Any]:
        return {"product": command.product, "note": note.text}

    @post("/embedded")
    async def place_embedded(
        self, command: Annotated[PlaceOrder, Body(embed=True)]
    ) -> dict[str, Any]:
        return {"product": command.product}

    @post("/mixed/{order_id}")
    async def place_mixed(
        self,
        order_id: int,
        command: PlaceOrder,
        user: Annotated[str, Depends(current_user)],
        dry_run: bool = False,
    ) -> dict[str, Any]:
        return {
            "order_id": order_id,
            "product": command.product,
            "user": user,
            "dry_run": dry_run,
        }

    @get("/by-string-annotation")
    async def by_string_annotation(self, command: "PlaceOrder") -> dict[str, Any]:
        return {"product": command.product}

    @sse("/stream", methods=[HTTPMethod.POST])
    async def stream(self, command: PlaceOrder) -> AsyncIterator[str]:
        yield command.product


@pytest.fixture(name="client")
def client_fixture() -> Generator[TestClient, None, None]:
    """FastAPI 플러그인과 OrderController만 올린 애플리케이션의 테스트 클라이언트."""
    app = (
        SpakkyApplication(ApplicationContext())
        .load_plugins(include={spakky.plugins.fastapi.PLUGIN_NAME})
        .add(OrderController)
    )
    app.start()
    try:
        yield TestClient(app.container.get(type_=FastAPI))
    finally:
        app.stop()


def test_post_immutable_parameter_expect_request_body_parsed(
    client: TestClient,
) -> None:
    """표식 없는 Immutable 인자는 JSON 본문에서 읽는다."""
    response = client.post("/orders", json={"product": "book", "quantity": 2})
    assert response.status_code == 200
    assert response.json() == {"product": "book", "quantity": 2}


def test_post_immutable_parameter_missing_field_expect_422_on_body(
    client: TestClient,
) -> None:
    """본문에 필수 필드가 없으면 본문 위치를 가리키는 422로 답한다."""
    response = client.post("/orders", json={"quantity": 2})
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "product"]


def test_post_optional_immutable_parameter_expect_body_optional(
    client: TestClient,
) -> None:
    """`| None` 인자는 본문 없이도 받고, 본문이 있으면 모델로 읽는다."""
    assert client.post("/orders/optional").json() == {"given": False}
    response = client.post("/orders/optional", json={"product": "book"})
    assert response.json() == {"given": True}


def test_post_two_model_parameters_expect_bodies_embedded_by_name(
    client: TestClient,
) -> None:
    """모델 인자가 둘이면 FastAPI 규칙대로 인자 이름을 키로 한 본문에서 읽는다."""
    response = client.post(
        "/orders/with-note",
        json={"command": {"product": "book"}, "note": {"text": "gift"}},
    )
    assert response.status_code == 200
    assert response.json() == {"product": "book", "note": "gift"}


def test_post_explicit_body_marker_expect_marker_kept(client: TestClient) -> None:
    """직접 쓴 Body(embed=True)는 바꾸지 않는다."""
    response = client.post("/orders/embedded", json={"command": {"product": "book"}})
    assert response.status_code == 200
    assert response.json() == {"product": "book"}
    assert client.post("/orders/embedded", json={"product": "book"}).status_code == 422


def test_post_model_with_path_query_and_dependency_expect_each_source_kept(
    client: TestClient,
) -> None:
    """모델 인자만 본문이 되고 경로·쿼리·의존성 인자는 그대로다."""
    response = client.post("/orders/mixed/7?dry_run=true", json={"product": "book"})
    assert response.status_code == 200
    assert response.json() == {
        "order_id": 7,
        "product": "book",
        "user": "user-1",
        "dry_run": True,
    }


def test_string_annotation_model_parameter_expect_request_body_parsed(
    client: TestClient,
) -> None:
    """문자열로 쓴 어노테이션도 핸들러의 전역 이름으로 풀어 본문으로 읽는다."""
    response = client.request(
        "GET", "/orders/by-string-annotation", json={"product": "book"}
    )
    assert response.status_code == 200
    assert response.json() == {"product": "book"}


def test_sse_model_parameter_expect_request_body_parsed(client: TestClient) -> None:
    """SSE 라우트의 모델 인자도 본문에서 읽는다."""
    response = client.post("/orders/stream", json={"product": "book"})
    assert response.status_code == 200
    assert response.text == 'data: "book"\n\n'


def test_openapi_model_parameter_expect_request_body_schema(client: TestClient) -> None:
    """OpenAPI 문서에 모델이 쿼리 파라미터가 아니라 requestBody로 나온다."""
    operation = client.get("/openapi.json").json()["paths"]["/orders"]["post"]
    assert "parameters" not in operation
    schema = operation["requestBody"]["content"]["application/json"]["schema"]
    assert schema == {"$ref": "#/components/schemas/PlaceOrder"}


def test_mark_default_marker_expect_parameter_unchanged() -> None:
    """기본값으로 쓴 FastAPI 표식(Query, Depends)이 있으면 인자를 바꾸지 않는다."""

    def handler(
        queried: PlaceOrder = Query(),  # noqa: B008 - FastAPI 기본값 표식을 확인한다
        injected: PlaceOrder = Depends(),  # noqa: B008 - FastAPI 기본값 표식을 확인한다
    ) -> None: ...

    original = signature(handler)
    assert ModelBodyParameters.mark(original, handler) == original


def test_mark_unresolvable_string_annotation_expect_annotation_left_to_fastapi() -> (
    None
):
    """풀 수 없는 문자열 어노테이션은 쓴 그대로 FastAPI에 넘긴다."""

    def handler(command: "NotDefinedAnywhere") -> None: ...  # type: ignore[name-defined] - 풀 수 없는 이름을 확인한다  # noqa: F821

    original = signature(handler)
    assert ModelBodyParameters.mark(original, handler) == original


def test_mark_one_unresolvable_annotation_expect_other_parameters_marked() -> None:
    """한 인자의 이름을 풀 수 없어도 같은 핸들러의 모델 인자에는 Body 표식을 더한다."""
    handler = RefundController.refund

    marked = ModelBodyParameters.mark(signature(handler), handler)

    declared, marker = get_args(marked.parameters["command"].annotation)
    assert declared is Refund
    assert type(marker) is type(Body())
    assert marked.parameters["amount"] == signature(handler).parameters["amount"]


def test_post_handler_with_one_unresolvable_annotation_expect_model_read_from_body() -> (
    None
):
    """TYPE_CHECKING 안에서만 import한 이름이 다른 인자에 있어도 모델 인자는 본문에서 읽는다."""
    app = (
        SpakkyApplication(ApplicationContext())
        .load_plugins(include={spakky.plugins.fastapi.PLUGIN_NAME})
        .add(RefundController)
    )
    app.start()
    try:
        client = TestClient(app.container.get(type_=FastAPI))
        response = client.post("/refunds", json={"order_id": "order-1"})
    finally:
        app.stop()
    assert response.status_code == 200
    assert response.json() == {"order_id": "order-1", "amount": None}


def test_mark_string_annotation_added_outside_handler_expect_parameter_unchanged() -> (
    None
):
    """핸들러에 없는 인자의 문자열 어노테이션은 풀 대상이 없으므로 그대로 둔다."""

    def handler(command: "PlaceOrder") -> None: ...

    extra = Parameter("extra", Parameter.KEYWORD_ONLY, annotation="PlaceOrder")
    original = Signature([*signature(handler).parameters.values(), extra])
    marked = ModelBodyParameters.mark(original, handler)
    assert marked.parameters["extra"] == extra
    declared, marker = get_args(marked.parameters["command"].annotation)
    assert declared is PlaceOrder
    assert type(marker) is type(Body())


def test_mark_non_model_parameters_expect_signature_unchanged() -> None:
    """모델이 아닌 타입과 FastAPI 표식이 없는 Annotated는 판단 대상이 아니다."""

    def handler(
        name: str,
        limit: Annotated[int, "page size"],
        tags: list[str] | None = None,
    ) -> None: ...

    original = signature(handler)
    assert ModelBodyParameters.mark(original, handler) == original


def test_mark_annotated_model_without_fastapi_marker_expect_body_added() -> None:
    """FastAPI 표식이 없는 Annotated 모델 인자에는 Body 표식을 더한다."""

    def handler(command: Annotated[PlaceOrder, "the order"]) -> None: ...

    marked = ModelBodyParameters.mark(signature(handler), handler)
    metadata = marked.parameters["command"].annotation.__metadata__
    assert metadata[0] == "the order"
    assert type(metadata[1]) is type(Body())
