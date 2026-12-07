"""Tests for finding pods and the pod each constructor parameter receives."""

from pathlib import Path

from spakky.language_server.places import FindingSeverity, Insertion, Place
from spakky.language_server.pods import (
    ChoiceReason,
    DependencyState,
    PodAnalyzer,
    PodGraph,
    PodKind,
)

from tests.library import FINES, PAYMENTS, line_of, write_library

_FILE = "lending.py"
_PAYMENTS = "payments.py"
_FINES = "fines.py"
_PRIMARY_IMPORT = "from spakky.core.pod.annotations.primary import Primary\n"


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
        ("CardGateway", "PaymentGateway"),
        ("BankGateway", "PaymentGateway"),
        ("paper_receipt", "Pod"),
        ("mail_receipt", "Pod"),
        ("PaperLedger", "Pod"),
        ("CloudLedger", "Pod"),
        ("PayFineWorkflow", "Workflow"),
        ("LocalFineTable", "Gateway"),
        ("RemoteFineTable", "Gateway"),
        ("FineCalculator", "Gateway"),
    }
    kinds = {pod.name: pod.kind for pod in graph.pods}
    assert kinds["audit_log"] is PodKind.FUNCTION
    assert kinds["LendBookUseCase"] is PodKind.CLASS


def test_analyze_with_project_stereotype_expect_pod_with_its_parameters(
    tmp_path: Path,
) -> None:
    """Pod이나 UseCase를 상속한 프로젝트 데코레이터가 붙은 클래스도 pod이다."""
    graph = _graph(tmp_path)

    assert {pod.name for pod in graph.pods} >= {"CardGateway", "PayFineWorkflow"}
    assert {pod.name for pod in graph.pods}.isdisjoint(
        {"Gateway", "PaymentGateway", "Workflow", "IPaymentGateway"}
    )
    assert _states(graph, "PayFineWorkflow") == {
        "gateway": (DependencyState.AMBIGUOUS, []),
        "receipt": (DependencyState.AMBIGUOUS, []),
        "ledger": (DependencyState.AMBIGUOUS, []),
    }


def test_analyze_expect_reason_each_pod_was_chosen(tmp_path: Path) -> None:
    """고른 pod마다 하나뿐이어서인지, @Primary여서인지, 이름이 같아서인지 남긴다."""
    owner = next(p for p in _graph(tmp_path).pods if p.name == "LendBookUseCase")
    reasons = {d.name: d.reason for d in owner.dependencies}

    assert reasons == {
        "loans": ChoiceReason.PRIMARY,
        "notifier": ChoiceReason.NOT_CHOSEN,
        "clock": ChoiceReason.NOT_CHOSEN,
        "bus": ChoiceReason.NOT_CHOSEN,
        "notifiers": ChoiceReason.NOT_CHOSEN,
        "picked": ChoiceReason.NOT_CHOSEN,
        "sms": ChoiceReason.NAME,
        "audit": ChoiceReason.ONLY_CANDIDATE,
        "later": ChoiceReason.NOT_CHOSEN,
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
        (
            line_of("self, gateway: IPaymentGateway", PAYMENTS),
            FindingSeverity.ERROR,
            "2 pods provide IPaymentGateway (CardGateway, BankGateway). Mark one "
            "with @Primary, or select one with a Qualifier.",
        ),
        (
            line_of("self, gateway: IPaymentGateway", PAYMENTS),
            FindingSeverity.ERROR,
            "2 pods provide Receipt (paper_receipt, mail_receipt). Mark one "
            "with @Primary, or select one with a Qualifier.",
        ),
        (
            line_of("self, gateway: IPaymentGateway", PAYMENTS),
            FindingSeverity.ERROR,
            "2 pods provide ILedger (PaperLedger, CloudLedger). Mark one "
            "with @Primary, or select one with a Qualifier.",
        ),
        (
            line_of("table: IFineTable", FINES),
            FindingSeverity.ERROR,
            "2 pods provide IFineTable (LocalFineTable, RemoteFineTable). Mark one "
            "with @Primary, or select one with a Qualifier.",
        ),
    }


def test_findings_expect_ambiguous_finding_names_its_parameter(tmp_path: Path) -> None:
    """고를 수 없는 인자의 경고에는 그 pod과 인자 이름이 붙고, 다른 경고에는 없다."""
    parameters = {
        f.message.split(" (")[0]: f.parameter for f in _graph(tmp_path).findings()
    }

    assert parameters["2 pods provide Receipt"] == (
        "payments.PayFineWorkflow",
        "receipt",
    )
    assert parameters["No pod in this workspace provides IClock."] is None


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


def test_hover_on_parameter_expect_chosen_pod_and_reason(tmp_path: Path) -> None:
    """인자에 올리면 주입될 pod과 그 pod을 고른 규칙, 후보 목록이 나온다."""
    graph = _graph(tmp_path)
    cached = f"**CachedLoanRepository** (`lending.py:{line_of('class CachedLoan')}`, primary)"
    sql = f"**SqlLoanRepository** (`lending.py:{line_of('class SqlLoan')}`)"
    sms = f"**SmsNotifier** (`lending.py:{line_of('class SmsNotifier')}`)"
    email = f"**EmailNotifier** (`lending.py:{line_of('class EmailNotifier')}`)"

    assert graph.hover(_FILE, line_of("loans: ILoanRepository,"), 8) == (
        "**loans**: `ILoanRepository`\n\n"
        f"Injects {cached}: it is the only `@Primary` among the 2 pods that "
        "provide `ILoanRepository`.\n\n"
        f"Candidates:\n- {sql}\n- {cached}"
    )
    assert graph.hover(_FILE, line_of("sms: INotifier,"), 8) == (
        "**sms**: `INotifier`\n\n"
        f"Injects {sms}: its pod name equals the parameter name `sms`, among "
        "the 2 pods that provide `INotifier`.\n\n"
        f"Candidates:\n- {email}\n- {sms}"
    )
    assert graph.hover(_FILE, line_of('audit: "AuditLog",'), 8) == (
        "**audit**: `AuditLog`\n\n"
        f"Injects **audit_log** (`lending.py:{line_of('def audit_log(')}`): "
        "it is the only pod that provides `AuditLog`."
    )


def test_hover_on_parameter_without_one_pod_expect_what_happens_instead(
    tmp_path: Path,
) -> None:
    """pod 하나로 정해지지 않는 인자에 올리면 그 대신 일어나는 일이 나온다."""
    graph = _graph(tmp_path)
    sms = f"**SmsNotifier** (`lending.py:{line_of('class SmsNotifier')}`)"
    email = f"**EmailNotifier** (`lending.py:{line_of('class EmailNotifier')}`)"
    candidates = f"Candidates:\n- {email}\n- {sms}"

    assert graph.hover(_FILE, line_of("notifier: INotifier,"), 8) == (
        "**notifier**: `INotifier`\n\n"
        "Ambiguous: 2 pods provide `INotifier` and the container cannot choose "
        "one. It takes the only `@Primary`, or else the pod whose name equals "
        f"the parameter name.\n\n{candidates}"
    )
    assert graph.hover(_FILE, line_of("notifiers: list[INotifier],"), 8) == (
        "**notifiers**: `INotifier`\n\n"
        "Injects all 2 pods that provide `INotifier`, as a collection."
        f"\n\n{candidates}"
    )
    assert graph.hover(_FILE, line_of("picked: Annotated"), 8) == (
        "**picked**: `INotifier`\n\n"
        "Its `Qualifier` chooses one of the 2 pods that provide `INotifier` "
        f"when the application starts.\n\n{candidates}"
    )
    assert graph.hover(_FILE, line_of("clock: IClock,"), 8) == (
        "**clock**: `IClock`\n\nMissing: no pod in this workspace provides `IClock`."
    )
    assert graph.hover(_FILE, line_of("bus: IAsyncEventBus,"), 8) == (
        "**bus**: `IAsyncEventBus`\n\n"
        "`IAsyncEventBus` is provided outside this workspace."
    )


def test_hover_on_pod_expect_stereotype_provided_types_and_injections(
    tmp_path: Path,
) -> None:
    """pod 선언 줄에 올리면 스테레오타입, primary 여부, 제공 타입, 주입되는 곳이 나온다."""
    graph = _graph(tmp_path)

    assert graph.hover(_FILE, line_of("class CachedLoanRepository"), 0) == (
        "**CachedLoanRepository**: `Repository` pod, primary\n\n"
        "Provides: `ABC`, `CachedLoanRepository`, `ILoanRepository`\n\n"
        "Injected into 2 places:\n"
        f"- audit_log(loans) — `lending.py:{line_of('def audit_log(')}`\n"
        f"- LendBookUseCase(loans) — `lending.py:{line_of('loans: ILoanRepository,')}`"
    )
    assert graph.hover(_FILE, line_of("class EmailNotifier"), 0) == (
        "**EmailNotifier**: `Pod` pod\n\n"
        "Provides: `ABC`, `EmailNotifier`, `INotifier`\n\n"
        "Injected into 1 place:\n"
        f"- LendBookUseCase(notifiers) — `lending.py:{line_of('notifiers: list')}`"
    )
    assert graph.hover(_FILE, line_of("class ReminderHandler"), 0) == (
        "**ReminderHandler**: `EventHandler` pod\n\n"
        "Provides: `BaseHandler`, `ReminderHandler`\n\n"
        "Injected into 0 places."
    )
    assert graph.hover(_FILE, line_of("class IClock"), 0) is None


def test_hover_on_shared_line_expect_parameter_under_cursor_else_pod_else_all(
    tmp_path: Path,
) -> None:
    """한 줄에 여럿이면 커서 아래 인자, 없으면 그 줄의 pod, 그것도 없으면 그 줄의 인자 전부다."""
    graph = _graph(tmp_path)
    function_line = "def audit_log(loans: ILoanRepository) -> AuditLog:"
    shared_line = (
        "        self, gateway: IPaymentGateway, receipt: Receipt, ledger: ILedger"
    )

    on_parameter = graph.hover(
        _FILE, line_of(function_line), function_line.index("loans")
    )
    on_name = graph.hover(_FILE, line_of(function_line), 4)
    on_receipt = graph.hover(
        _PAYMENTS, line_of(shared_line, PAYMENTS), shared_line.index("receipt")
    )
    beside = graph.hover(_PAYMENTS, line_of(shared_line, PAYMENTS), 0)

    assert on_parameter is not None and on_parameter.startswith("**loans**")
    assert on_name is not None and on_name.startswith("**audit_log**: `Pod` pod")
    assert on_receipt is not None and on_receipt.startswith("**receipt**: `Receipt`")
    assert on_receipt.count("---") == 0
    assert beside is not None and beside.count("\n\n---\n\n") == 2


def test_symbols_expect_pods_whose_name_contains_the_query(tmp_path: Path) -> None:
    """이름에 검색어가 대소문자 구분 없이 들어간 pod을 돌려주고, 빈 검색어는 전부 돌려준다."""
    graph = _graph(tmp_path)

    assert {pod.name for pod in graph.symbols("GATEWAY")} == {
        "CardGateway",
        "BankGateway",
    }
    assert [pod.name for pod in graph.symbols("audit")] == ["audit_log"]
    assert graph.symbols("") == graph.pods
    assert graph.symbols("no such pod") == ()


def test_primary_fixes_expect_class_candidates_of_an_ambiguous_parameter(
    tmp_path: Path,
) -> None:
    """고를 수 없는 인자의 클래스 후보마다 @Primary를 붙일 자리를 돌려준다."""
    graph = _graph(tmp_path)

    fixes = graph.primary_fixes("lending.LendBookUseCase", "notifier")

    assert [pod.name for pod in fixes] == ["EmailNotifier", "SmsNotifier"]
    assert fixes[0].mark_primary == (
        Insertion(Place(_FILE, line_of('@Pod(name="email")')), "@Primary()\n"),
    )


def test_primary_fixes_without_import_expect_import_after_the_last_import(
    tmp_path: Path,
) -> None:
    """파일에 Primary import가 없으면 마지막 import 다음 줄에 import를 넣는다."""
    graph = _graph(tmp_path)

    fixes = graph.primary_fixes("fines.FineCalculator", "table")

    assert fixes[1].mark_primary == (
        Insertion(
            Place(_FINES, line_of("from stereotypes import Gateway", FINES) + 1),
            _PRIMARY_IMPORT,
        ),
        Insertion(
            Place(_FINES, line_of("class RemoteFineTable", FINES) - 1), "@Primary()\n"
        ),
    )


def test_primary_fixes_with_aliased_import_expect_the_alias(tmp_path: Path) -> None:
    """Primary를 다른 이름으로 import한 파일에서는 그 이름으로 붙인다."""
    graph = _graph(tmp_path)

    fixes = graph.primary_fixes("payments.PayFineWorkflow", "gateway")

    assert [pod.name for pod in fixes] == ["CardGateway", "BankGateway"]
    assert fixes[0].mark_primary == (
        Insertion(
            Place(_PAYMENTS, line_of("class CardGateway", PAYMENTS) - 1),
            "@Preferred()\n",
        ),
    )


def test_primary_fixes_expect_nothing_when_primary_cannot_settle_it(
    tmp_path: Path,
) -> None:
    """함수 pod, 이미 @Primary가 둘인 후보, 고를 수 있는 인자에는 고칠 것을 내지 않는다."""
    graph = _graph(tmp_path)

    assert graph.primary_fixes("payments.PayFineWorkflow", "receipt") == ()
    assert graph.primary_fixes("payments.PayFineWorkflow", "ledger") == ()
    assert graph.primary_fixes("lending.LendBookUseCase", "loans") == ()
    assert graph.primary_fixes("lending.LendBookUseCase", "no_such_parameter") == ()
    assert graph.primary_fixes("", "") == ()
