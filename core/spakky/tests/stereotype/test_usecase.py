from spakky.core.pod.annotations.pod import Pod
from spakky.core.stereotype.usecase import UseCase, use_case


def test_usecase() -> None:
    """@UseCase 데코레이터가 클래스에 올바르게 적용되고 조회되는지 검증한다."""

    @UseCase()
    class SampleService: ...

    class NonAnnotated: ...

    assert UseCase.get_or_none(SampleService) is not None
    assert UseCase.get_or_none(NonAnnotated) is None


def test_use_case_shorthand_expect_class_registered_as_default_use_case() -> None:
    """괄호 없는 @use_case이 인자 없는 @UseCase()와 같은 Pod으로 클래스를 등록한다."""

    @use_case
    class Sample: ...

    declared = UseCase.get(Sample)

    assert declared.type_ is Sample
    assert declared.scope is Pod.Scope.SINGLETON
