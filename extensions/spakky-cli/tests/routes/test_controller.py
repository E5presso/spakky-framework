"""A controller a test declares for itself is not an entry point of the application."""

from spakky.plugins.fastapi.routes import get
from spakky.plugins.fastapi.stereotypes.api_controller import ApiController


@ApiController("/only-in-a-test")
class FakeController:
    @get("")
    async def never(self) -> None: ...
