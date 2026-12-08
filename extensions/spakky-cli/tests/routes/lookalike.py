"""Decorators that are only called what the framework's are called."""

import spakky.plugins.fastapi.routes as fastapi_routes
from elsewhere.routing import ApiController, get
from elsewhere.tasks import TaskHandler, task
from spakky.core.pod.annotations.pod import Pod
from spakky.plugins.fastapi.routes import get as framework_get
from spakky.plugins.fastapi.stereotypes.api_controller import (
    ApiController as FrameworkController,
)


@ApiController("/imitation")
class ImitationController:
    @get("/never")
    async def never(self) -> None: ...

    @framework_get("/not-in-a-framework-controller")
    async def stray(self) -> None: ...


@TaskHandler()
class ImitationTaskHandler:
    @task
    def never(self) -> None: ...


@Pod()
class PlainPod:
    @framework_get("/not-a-controller")
    async def stray(self) -> None: ...


@FrameworkController("/aliased")
class AliasedController:
    @get("/from-elsewhere")
    async def not_a_route(self) -> None: ...

    @framework_get("/by-alias")
    async def by_alias(self) -> None: ...

    @fastapi_routes.post("/by-module")
    async def by_module(self) -> None: ...
