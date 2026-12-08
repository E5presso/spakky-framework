from collections.abc import Callable
from dataclasses import dataclass
from types import MethodType
from typing import Any

import pytest

from spakky.core.aop.aspect import Aspect
from spakky.core.aop.interfaces.aspect import IAspect
from spakky.core.aop.pointcut import Around
from spakky.core.application.application_context import ApplicationContext
from spakky.core.common.annotation import FunctionAnnotation
from spakky.core.common.types import Func
from spakky.core.pod.annotations.pod import Pod
from tests.aop.apps.dummy import AsyncDummyUseCase, DummyUseCase


class InstanceBoundMethod:
    """클래스에서 읽으면 자기 자신을, 인스턴스에서 읽으면 bound method를 돌려주는 descriptor."""

    def __init__(self, function: Callable[..., object]) -> None:
        self.function = function

    def __get__(self, instance: object, owner: type | None = None) -> object:
        if instance is None:
            return self
        return MethodType(self.function, instance)


class ClassAccessRefusingMethod:
    """클래스에서 읽으면 AttributeError를 내는 descriptor."""

    def __init__(self, function: Callable[..., object]) -> None:
        self.function = function

    def __get__(self, instance: object, owner: type | None = None) -> object:
        if instance is None:
            raise AttributeError("instance only")
        return MethodType(self.function, instance)


def test_post_processor_with_complete_application_context(
    application_context: ApplicationContext,
) -> None:
    """ApplicationContext에서 AOP PostProcessor가 적용된 Pod이 정상 동작함을 검증한다."""
    usecase: DummyUseCase = application_context.get(type_=DummyUseCase)

    assert usecase.execute() == "Hello, World!"
    assert usecase.name == application_context.get(type_=str)


@pytest.mark.asyncio
async def test_post_processor_with_complete_application_context_async(
    application_context: ApplicationContext,
) -> None:
    """ApplicationContext에서 AOP PostProcessor가 적용된 비동기 Pod이 정상 동작함을 검증한다."""
    usecase: AsyncDummyUseCase = application_context.get(type_=AsyncDummyUseCase)

    assert await usecase.execute() == "Hello, World!"
    assert usecase.name == application_context.get(type_=str)


@pytest.mark.asyncio
async def test_async_advisor_cache_hit_expect_same_result(
    application_context: ApplicationContext,
) -> None:
    """같은 비동기 메서드를 두 번 호출하면 advisor 캐시가 히트된다."""
    usecase: AsyncDummyUseCase = application_context.get(type_=AsyncDummyUseCase)

    # 첫 번째 호출 - 캐시 미스, advisor 생성
    first_result = await usecase.execute()
    # 두 번째 호출 - 캐시 히트 (line 69->79 커버)
    second_result = await usecase.execute()

    assert first_result == second_result == "Hello, World!"


@pytest.mark.parametrize(
    "method_decorator",
    [
        pytest.param(InstanceBoundMethod, id="returns-itself-on-class"),
        pytest.param(ClassAccessRefusingMethod, id="raises-on-class"),
    ],
)
def test_post_processor_only_annotated_member_is_instance_bound_descriptor_expect_advice_applied(
    method_decorator: Callable[[Callable[..., object]], Any],
) -> None:
    """어노테이션이 붙은 유일한 멤버가 인스턴스에서만 bound method가 되는 descriptor여도 프록시와 advice가 적용된다."""
    intercepted: list[str] = []

    @dataclass
    class Audited(FunctionAnnotation): ...

    @Aspect()
    class AuditAspect(IAspect):
        @Around(Audited.exists)
        def around(self, joinpoint: Func, *args: Any, **kwargs: Any) -> Any:
            intercepted.append("audited")
            return joinpoint(*args, **kwargs)

    @Pod()
    class OnlyDescriptor:
        @method_decorator
        @Audited()
        def run(self) -> str:
            return "ran"

    context = ApplicationContext()
    context.add(AuditAspect)
    context.add(OnlyDescriptor)
    context.start()
    try:
        pod = context.get(type_=OnlyDescriptor)

        assert type(pod) is not OnlyDescriptor
        assert pod.run() == "ran"
        assert intercepted == ["audited"]
    finally:
        context.stop()
