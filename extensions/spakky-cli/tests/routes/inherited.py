"""A stereotype of the project's own, and routes a controller inherits."""

from dataclasses import dataclass

from spakky.plugins.fastapi.routes import get
from spakky.plugins.fastapi.stereotypes.api_controller import ApiController


@dataclass(eq=False)
class AdminController(ApiController): ...


class HealthRoutes:
    @get("/ping")
    async def ping(self) -> str:
        return "pong"

    @get("/version")
    async def version(self) -> str:
        return "1"


@AdminController("/admin")
class AdminPanelController(HealthRoutes):
    @get("/version")
    async def version(self) -> str:
        return "2"
