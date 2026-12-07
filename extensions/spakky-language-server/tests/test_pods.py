"""Tests for finding pods and the pod each constructor parameter receives."""

from pathlib import Path

from spakky.language_server.places import FindingSeverity, Place
from spakky.language_server.pods import DependencyState, PodAnalyzer, PodGraph

from tests.library import line_of, write_library

_FILE = "lending.py"


def _graph(root: Path) -> PodGraph:
    return PodAnalyzer.analyze(write_library(root))


def _states(graph: PodGraph, pod: str) -> dict[str, tuple[DependencyState, list[str]]]:
    owner = next(p for p in graph.pods if p.name == pod)
    return {
        d.name: (d.state, [c.rsplit(".", 1)[-1] for c in d.chosen])
        for d in owner.dependencies
    }


def test_analyze_expect_class_and_function_pods_with_stereotypes(
    tmp_path: Path,
) -> None:
    """클래스 pod과 함수 pod을 데코레이터 이름과 함께 찾는다."""
    graph = _graph(tmp_path)

    assert {(pod.name, pod.stereotype) for pod in graph.pods} == {
        ("SqlLoanRepository", "Repository"),
        ("CachedLoanRepository", "Repository"),
        ("EmailNotifier", "Pod"),
        ("SmsNotifier", "Pod"),
        ("audit_log", "Pod"),
        ("LendBookUseCase", "UseCase"),
        ("ReminderHandler", "EventHandler"),
        ("Shelf", "Pod"),
        ("Catalog", "Pod"),
    }


def test_analyze_expect_each_parameter_resolved_like_the_container(
    tmp_path: Path,
) -> None:
    """인자마다 컨테이너가 고를 pod과 고르지 못하는 이유를 계산한다."""
    states = _states(_graph(tmp_path), "LendBookUseCase")

    assert states == {
        "loans": (DependencyState.RESOLVED, ["CachedLoanRepository"]),
        "notifier": (DependencyState.AMBIGUOUS, []),
        "clock": (DependencyState.MISSING, []),
        "bus": (DependencyState.EXTERNAL, []),
        "notifiers": (DependencyState.COLLECTION, ["EmailNotifier", "SmsNotifier"]),
        "picked": (DependencyState.QUALIFIED, []),
        "sms": (DependencyState.RESOLVED, ["SmsNotifier"]),
        "audit": (DependencyState.RESOLVED, ["audit_log"]),
        "later": (DependencyState.EXTERNAL, []),
    }


def test_analyze_with_inherited_constructor_expect_base_parameters(
    tmp_path: Path,
) -> None:
    """__init__이 없는 pod은 부모 클래스의 __init__ 인자를 받는다."""
    states = _states(_graph(tmp_path), "ReminderHandler")

    assert states["lend"] == (DependencyState.RESOLVED, ["LendBookUseCase"])


def test_targets_on_parameter_expect_candidate_pods(tmp_path: Path) -> None:
    """생성자 인자에서 그 인자의 후보 pod 선언으로 간다."""
    graph = _graph(tmp_path)

    targets = graph.targets(_FILE, line_of("loans: ILoanRepository,"), 10)

    assert targets == (
        Place(_FILE, line_of("class SqlLoanRepository")),
        Place(_FILE, line_of("class CachedLoanRepository")),
    )


def test_targets_on_pod_expect_parameters_it_is_injected_into(tmp_path: Path) -> None:
    """pod 선언에서 그 pod이 주입되는 인자로 간다."""
    graph = _graph(tmp_path)

    targets = graph.targets(_FILE, line_of("class CachedLoanRepository"), 0)

    assert targets == (
        Place(_FILE, line_of("def audit_log(")),
        Place(_FILE, line_of("loans: ILoanRepository,")),
    )


def test_targets_with_two_parameters_on_a_line_expect_the_one_under_the_cursor(
    tmp_path: Path,
) -> None:
    """한 줄에 인자가 둘이면 커서가 놓인 인자의 pod만 돌려준다."""
    graph = _graph(tmp_path)
    line = line_of("def __init__(self, lend: LendBookUseCase, bus")
    column = "    def __init__(self, lend: LendBookUseCase, bus: IAsyncEventBus)".index(
        "lend"
    )

    assert graph.targets(_FILE, line, column) == (
        Place(_FILE, line_of("class LendBookUseCase")),
    )
    assert graph.targets("contracts.py", 1, 0) == ()


def test_lenses_expect_injection_count_and_chosen_pod(tmp_path: Path) -> None:
    """pod 위에는 주입되는 곳의 수가, 인자 위에는 주입될 pod이 나온다."""
    titles = {(lens.place.line, lens.title) for lens in _graph(tmp_path).lenses(_FILE)}

    assert (
        line_of("class CachedLoanRepository"),
        "pod: injected into 2 places",
    ) in titles
    assert (line_of("class LendBookUseCase"), "pod: injected into 1 place") in titles
    assert (
        line_of("loans: ILoanRepository,"),
        "loans ← CachedLoanRepository",
    ) in titles
    assert (
        line_of("notifier: INotifier,"),
        "notifier ← 2 pods, none chosen",
    ) in titles
    assert (line_of("clock: IClock,"), "clock ← no pod") in titles
    assert (
        line_of("bus: IAsyncEventBus,"),
        "bus ← IAsyncEventBus, provided outside this workspace",
    ) in titles
    assert (
        line_of("notifiers: list[INotifier],"),
        "notifiers ← all 2 pods of INotifier",
    ) in titles
    assert (
        line_of("picked: Annotated"),
        "picked ← one of 2 pods, chosen by its Qualifier",
    ) in titles
    assert _graph(tmp_path).lenses("contracts.py") == ()


def test_findings_expect_ambiguous_missing_and_cycle(tmp_path: Path) -> None:
    """고를 수 없는 인자, 제공하는 pod이 없는 인자, pod 순환을 보고한다."""
    findings = {
        (f.place.line, f.severity, f.message) for f in _graph(tmp_path).findings()
    }

    assert findings == {
        (
            line_of("notifier: INotifier,"),
            FindingSeverity.ERROR,
            "2 pods provide INotifier (EmailNotifier, SmsNotifier). Mark one with "
            "@Primary, or select one with a Qualifier.",
        ),
        (
            line_of("clock: IClock,"),
            FindingSeverity.WARNING,
            "No pod in this workspace provides IClock.",
        ),
        (
            line_of('catalog: "Catalog"'),
            FindingSeverity.ERROR,
            "Pod dependency cycle: Shelf -> Catalog -> Shelf.",
        ),
        (
            line_of("shelf: Shelf"),
            FindingSeverity.ERROR,
            "Pod dependency cycle: Shelf -> Catalog -> Shelf.",
        ),
    }


def test_tree_expect_dependencies_and_users_of_each_pod(tmp_path: Path) -> None:
    """pod마다 받는 것과 주입되는 곳이 트리 데이터로 나온다."""
    tree = {pod["name"]: pod for pod in _graph(tmp_path).tree()}

    assert tree["CachedLoanRepository"]["primary"] is True
    assert tree["CachedLoanRepository"]["injectedInto"] == [
        {
            "id": "lending.audit_log",
            "name": "audit_log",
            "parameter": "loans",
            "place": {"path": _FILE, "line": line_of("def audit_log(")},
        },
        {
            "id": "lending.LendBookUseCase",
            "name": "LendBookUseCase",
            "parameter": "loans",
            "place": {"path": _FILE, "line": line_of("loans: ILoanRepository,")},
        },
    ]
    assert tree["audit_log"]["dependencies"] == [
        {
            "name": "loans",
            "type": "ILoanRepository",
            "state": "resolved",
            "place": {"path": _FILE, "line": line_of("def audit_log(")},
            "pods": [
                {
                    "id": "lending.CachedLoanRepository",
                    "name": "CachedLoanRepository",
                    "place": {
                        "path": _FILE,
                        "line": line_of("class CachedLoanRepository"),
                    },
                }
            ],
        }
    ]
