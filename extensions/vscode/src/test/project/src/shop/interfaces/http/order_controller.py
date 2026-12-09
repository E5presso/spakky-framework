"""HTTP routes under `/orders`."""

from spakky.plugins.fastapi.routes import (
    delete,
    get,
    head,
    options,
    patch,
    post,
    put,
    websocket,
)
from spakky.plugins.fastapi.stereotypes.api_controller import ApiController


@ApiController("/orders")
class OrderController:
    """Takes and lists orders over HTTP."""

    @get("")
    async def list_orders(self) -> list[str]:
        """List the orders."""
        return []

    @post("", status_code=201)
    async def place(self) -> str:
        """Place an order."""
        return ""

    @get("/{order_id}")
    async def show(self, order_id: str) -> str:
        """Show one order."""
        return order_id

    @put("/{order_id}")
    async def replace(self, order_id: str) -> str:
        """Replace an order."""
        return order_id

    @patch("/{order_id}")
    async def amend(self, order_id: str) -> str:
        """Change part of an order."""
        return order_id

    @head("/{order_id}")
    async def exists(self, order_id: str) -> None:
        """Tell whether an order exists."""

    @options("")
    async def allowed(self) -> list[str]:
        """List what can be done with orders."""
        return []

    @delete("/{order_id}")
    async def cancel(self, order_id: str) -> None:
        """Cancel an order."""

    @websocket("/live")
    async def live(self, socket: object) -> None:
        """Send each order as it is placed."""
