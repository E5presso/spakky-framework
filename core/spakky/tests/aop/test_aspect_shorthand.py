"""Paren-less decorator forms of the aspect stereotypes."""

import pytest

from spakky.core.aop.aspect import Aspect, AsyncAspect, aspect, async_aspect
from spakky.core.aop.error import AspectInheritanceError
from spakky.core.aop.interfaces.aspect import IAspect, IAsyncAspect


def test_aspect_shorthand_expect_class_registered_as_sync_aspect() -> None:
    """괄호 없는 @aspect가 IAspect 구현을 동기 aspect로 등록한다."""

    @aspect
    class Sample(IAspect): ...

    assert Aspect.get(Sample).type_ is Sample


def test_async_aspect_shorthand_expect_class_registered_as_async_aspect() -> None:
    """괄호 없는 @async_aspect가 IAsyncAspect 구현을 비동기 aspect로 등록한다."""

    @async_aspect
    class Sample(IAsyncAspect): ...

    assert AsyncAspect.get(Sample).type_ is Sample


def test_aspect_shorthand_on_non_aspect_class_expect_inheritance_error() -> None:
    """괄호 없는 @aspect도 IAspect를 구현하지 않은 클래스를 거부한다."""
    with pytest.raises(AspectInheritanceError):

        @aspect
        class Sample: ...
