"""Controller whose handler has one annotation that cannot be resolved at runtime."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from spakky.core.common.mutability import Immutable

from spakky.plugins.fastapi.routes import post
from spakky.plugins.fastapi.stereotypes.api_controller import ApiController

if TYPE_CHECKING:
    from decimal import Decimal


class Refund(Immutable):
    order_id: str


@ApiController("/refunds")
class RefundController:
    @post("")
    async def refund(
        self, command: Refund, amount: Decimal | None = None
    ) -> dict[str, Any]:
        """Refund an order; `Decimal` is a name only the type checker sees."""
        return {"order_id": command.order_id, "amount": amount}
