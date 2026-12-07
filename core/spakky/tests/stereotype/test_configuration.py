from spakky.core.pod.annotations.pod import Pod
from spakky.core.stereotype.configuration import Configuration, configuration


def test_configuration() -> None:
    """@Configuration 데코레이터가 클래스에 올바르게 적용되고 조회되는지 검증한다."""

    @Configuration()
    class SampleEnvironment: ...

    class NonAnnotated: ...

    assert Configuration.get_or_none(SampleEnvironment) is not None
    assert Configuration.get_or_none(NonAnnotated) is None


def test_configuration_shorthand_expect_class_registered_as_default_configuration() -> (
    None
):
    """괄호 없는 @configuration이 인자 없는 @Configuration()와 같은 Pod으로 클래스를 등록한다."""

    @configuration
    class Sample: ...

    declared = Configuration.get(Sample)

    assert declared.type_ is Sample
    assert declared.scope is Pod.Scope.SINGLETON
