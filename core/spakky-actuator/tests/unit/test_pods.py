"""Tests for the actuator view of the running container's Pods."""

from spakky.actuator.pods import ActuatorPodsService
from spakky.actuator.result import PodScopeName
from spakky.core.application.application import SpakkyApplication
from spakky.core.application.application_context import ApplicationContext
from spakky.core.pod.annotations.lazy import Lazy
from spakky.core.pod.annotations.pod import Pod


@Pod(name="clock")
class Clock:
    """Pod injected into another Pod."""


@Pod(name="greeter")
class Greeter:
    """Pod that receives the clock."""

    def __init__(self, clock: Clock) -> None:
        self.clock = clock


@Lazy()
@Pod(name="lazy_report", scope=Pod.Scope.PROTOTYPE)
class LazyReport:
    """Pod that nothing asks for."""


@Pod(name="greeting")
def greeting() -> str:
    """Pod declared as a function."""
    return "hello"


def _service() -> ActuatorPodsService:
    app = (
        SpakkyApplication(ApplicationContext())
        .add(Clock)
        .add(Greeter)
        .add(LazyReport)
        .add(greeting)
        .add(ActuatorPodsService)
    )
    app.start()
    return app.container.get(ActuatorPodsService)


def test_evaluate_pods_expect_pods_ordered_by_name() -> None:
    """등록된 Pod가 이름 순으로 모두 나온다."""
    result = _service().evaluate_pods()

    assert [pod.name for pod in result.pods] == [
        "actuator_pods_service",
        "clock",
        "greeter",
        "greeting",
        "lazy_report",
    ]


def test_evaluate_pods_instantiated_pod_expect_injections_and_time() -> None:
    """만들어진 Pod는 주입받은 Pod와 생성 시간이 나온다."""
    pods = {pod.name: pod for pod in _service().evaluate_pods().pods}

    greeter = pods["greeter"]

    assert greeter.instantiated is True
    assert greeter.module == __name__
    assert greeter.qualname == "Greeter"
    assert greeter.scope is PodScopeName.SINGLETON
    assert greeter.elapsed_seconds is not None
    assert greeter.elapsed_seconds >= 0
    assert greeter.instantiation_count == 1
    assert [(d.parameter, d.pods) for d in greeter.dependencies] == [
        ("clock", ("clock",))
    ]


def test_evaluate_pods_function_pod_expect_function_qualname() -> None:
    """함수로 선언한 Pod는 그 함수의 이름으로 나온다."""
    pods = {pod.name: pod for pod in _service().evaluate_pods().pods}

    assert pods["greeting"].qualname == "greeting"


def test_evaluate_pods_lazy_pod_expect_not_instantiated() -> None:
    """아무도 요청하지 않은 Lazy Pod는 만들어지지 않은 것으로 나온다."""
    pods = {pod.name: pod for pod in _service().evaluate_pods().pods}

    lazy = pods["lazy_report"]

    assert lazy.instantiated is False
    assert lazy.scope is PodScopeName.PROTOTYPE
    assert lazy.elapsed_seconds is None
    assert lazy.instantiation_count == 0
    assert lazy.dependencies == ()
