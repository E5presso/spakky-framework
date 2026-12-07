from spakky.core.pod.annotations.pod import Pod
from spakky.data.stereotype.repository import Repository, repository


def test_repository() -> None:
    """@Repository 어노테이션이 클래스에 적용되고 탐지되는지 검증한다."""

    @Repository()
    class SampleRepository: ...

    class NonAnnotated: ...

    assert Repository.get_or_none(SampleRepository) is not None
    assert Repository.get_or_none(NonAnnotated) is None


def test_repository_shorthand_expect_class_registered_as_default_repository() -> None:
    """괄호 없는 @repository이 인자 없는 @Repository()와 같은 Pod으로 클래스를 등록한다."""

    @repository
    class Sample: ...

    declared = Repository.get(Sample)

    assert declared.type_ is Sample
    assert declared.scope is Pod.Scope.SINGLETON
