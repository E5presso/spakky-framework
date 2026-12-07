"""Paren-less decorator forms of the argument-free Pod annotations."""

from spakky.core.pod.annotations.lazy import Lazy, lazy
from spakky.core.pod.annotations.pod import Pod, pod
from spakky.core.pod.annotations.primary import Primary, primary


def test_pod_shorthand_expect_class_registered_as_unnamed_singleton() -> None:
    """괄호 없는 @pod가 클래스를 이름 없는 singleton Pod으로 등록한다."""

    @pod
    class Sample: ...

    declared = Pod.get(Sample)

    assert declared.type_ is Sample
    assert declared.name == "sample"
    assert declared.scope is Pod.Scope.SINGLETON


def test_pod_shorthand_expect_factory_function_registered_by_return_type() -> None:
    """괄호 없는 @pod가 factory 함수를 반환 타입의 Pod으로 등록한다."""

    class Product: ...

    @pod
    def product() -> Product:
        return Product()

    assert Pod.get(product).type_ is Product


def test_lazy_shorthand_expect_class_marked_lazy() -> None:
    """괄호 없는 @lazy가 @Lazy()처럼 클래스에 지연 초기화 표시를 남긴다."""

    @lazy
    @pod
    class Sample: ...

    class Eager: ...

    assert Lazy.exists(Sample) is True
    assert Lazy.exists(Eager) is False


def test_primary_shorthand_expect_class_marked_primary() -> None:
    """괄호 없는 @primary가 @Primary()처럼 클래스에 우선 구현 표시를 남긴다."""

    @primary
    @pod
    class Sample: ...

    class Other: ...

    assert Primary.exists(Sample) is True
    assert Primary.exists(Other) is False
