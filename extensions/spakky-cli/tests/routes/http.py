from spakky.plugins.fastapi.routes import delete, get, post, route, sse, websocket
from spakky.plugins.fastapi.routes.route import HTTPMethod
from spakky.plugins.fastapi.stereotypes.api_controller import ApiController

PREFIX = "/computed"
ALLOWED = [HTTPMethod.GET]


@ApiController("/orders", tags=["orders"])
class OrderController:
    @get("")
    async def list_orders(self) -> list[str]:
        return []

    @post("", status_code=201)
    async def place(self) -> str:
        return ""

    @delete("/{order_id}")
    async def cancel(self, order_id: str) -> None: ...

    @route("/{order_id}/status", methods=[HTTPMethod.PUT, HTTPMethod.GET])
    async def status(self, order_id: str) -> str:
        return ""

    @sse("/events")
    async def events(self):
        yield ""

    @websocket("/live")
    async def live(self, socket: object) -> None: ...

    def helper(self) -> None: ...


@ApiController(prefix=PREFIX)
class ComputedController:
    @get(path="/items")
    async def items(self) -> list[str]:
        return []

    @route("/any", methods=ALLOWED)
    async def any_method(self) -> None: ...


@ApiController("/reports")
class ReportController:
    @get(f"/{PREFIX}/latest")
    async def latest(self) -> str:
        return ""
