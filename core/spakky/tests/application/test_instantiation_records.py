"""Tests for the instantiation records an application context keeps."""

import pytest

from spakky.core.application.application_context import ApplicationContext
from spakky.core.pod.annotations.lazy import Lazy
from spakky.core.pod.annotations.pod import Pod


class Repository:
    """Base type that several Pods provide."""


@Pod(name="first_repository")
class FirstRepository(Repository):
    """First Repository Pod."""


@Pod(name="second_repository")
class SecondRepository(Repository):
    """Second Repository Pod."""


@Pod(name="clock")
class Clock:
    """Pod injected as a single dependency."""


@Pod(name="service")
class Service:
    """Pod with a single, a collection and an absent optional dependency."""

    def __init__(
        self,
        clock: Clock,
        repositories: list[Repository],
        missing: "Missing | None" = None,
    ) -> None:
        self.clock = clock
        self.repositories = repositories
        self.missing = missing


class Missing:
    """Type that no Pod provides."""


@Lazy()
@Pod(name="lazy_pod")
class LazyPod:
    """Pod that is created only on demand."""


@Pod(name="prototype", scope=Pod.Scope.PROTOTYPE)
class PrototypePod:
    """Pod created anew on every request."""


@Pod(name="exploding")
class ExplodingPod:
    """Pod whose constructor fails."""

    def __init__(self, clock: Clock) -> None:
        raise RuntimeError("cannot build")


def _started_context(*pods: type) -> ApplicationContext:
    context = ApplicationContext()
    for pod in pods:
        context.add(pod)
    context.start()
    return context


def test_instantiation_records_after_start_expect_injected_pod_names() -> None:
    """시작한 컨텍스트는 생성자 인자마다 실제로 주입한 Pod 이름을 기록한다."""
    context = _started_context(Clock, FirstRepository, SecondRepository, Service)

    record = context.instantiation_records["service"]

    assert record.pod_name == "service"
    assert record.instantiation_count == 1
    assert record.elapsed_seconds >= 0
    assert tuple(
        (injection.parameter, injection.pod_names) for injection in record.injections
    ) == (
        ("clock", ("clock",)),
        ("repositories", ("first_repository", "second_repository")),
        ("missing", ()),
    )
    context.stop()


def test_instantiation_records_lazy_pod_expect_recorded_only_after_get() -> None:
    """Lazy Pod는 누가 요청하기 전까지 기록이 없다."""
    context = _started_context(LazyPod)

    assert "lazy_pod" not in context.instantiation_records
    context.get(LazyPod)
    assert context.instantiation_records["lazy_pod"].injections == ()
    context.stop()


def test_instantiation_records_prototype_expect_count_grows() -> None:
    """Prototype Pod는 만들 때마다 기록의 생성 횟수가 는다."""
    context = _started_context(PrototypePod)
    before = context.instantiation_records["prototype"].instantiation_count

    context.get(PrototypePod)

    assert context.instantiation_records["prototype"].instantiation_count == (
        before + 1
    )
    context.stop()


def test_instantiation_records_after_stop_expect_empty() -> None:
    """컨텍스트를 멈추면 기록이 비워진다."""
    context = _started_context(Clock)

    context.stop()

    assert dict(context.instantiation_records) == {}


def test_instantiation_records_failed_start_expect_empty() -> None:
    """시작에 실패하면 그때까지 만든 Pod의 기록도 지워진다."""
    context = ApplicationContext()
    context.add(Clock)
    context.add(ExplodingPod)

    with pytest.raises(RuntimeError):
        context.start()

    assert dict(context.instantiation_records) == {}


def test_instantiation_records_snapshot_expect_not_changed_by_later_creation() -> None:
    """돌려받은 기록은 그 시점의 사본이라 뒤에 만든 Pod가 끼지 않는다."""
    context = _started_context(LazyPod)
    snapshot = context.instantiation_records

    context.get(LazyPod)

    assert "lazy_pod" not in snapshot
    context.stop()
