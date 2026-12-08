"""HTTP routes under `/orders`."""

from spakky.plugins.fastapi.routes import delete, get, post, websocket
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

    @delete("/{order_id}")
    async def cancel(self, order_id: str) -> None:
        """Cancel an order."""

    @websocket("/live")
    async def live(self, socket: object) -> None:
        """Send each order as it is placed."""
