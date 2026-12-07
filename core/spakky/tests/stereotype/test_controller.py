from spakky.core.pod.annotations.pod import Pod
from spakky.core.stereotype.controller import Controller, controller


def test_controller() -> None:
    """@Controller 데코레이터가 클래스에 올바르게 적용되고 조회되는지 검증한다."""

    @Controller()
    class SampleController: ...

    class NonAnnotated: ...

    assert Controller.get_or_none(SampleController) is not None
    assert Controller.get_or_none(NonAnnotated) is None


def test_controller_shorthand_expect_class_registered_as_default_controller() -> None:
    """괄호 없는 @controller이 인자 없는 @Controller()와 같은 Pod으로 클래스를 등록한다."""

    @controller
    class Sample: ...

    declared = Controller.get(Sample)

    assert declared.type_ is Sample
    assert declared.scope is Pod.Scope.SINGLETON
