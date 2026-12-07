//! Finding pods and the pod each constructor parameter receives.

mod common;

use std::collections::BTreeSet;

use common::{
    FINES, FINES_FILE, LENDING_FILE, PAYMENTS, PAYMENTS_FILE, Project, line_in, line_of, place,
};
use serde_json::json;
use spakky_analyzer::places::Insertion;
use spakky_analyzer::pods::{ChoiceReason, DependencyState, PodGraph, PodKind};

const PRIMARY_IMPORT: &str = "from spakky.core.pod.annotations.primary import Primary\n";
const AMBIGUOUS_ADVICE: &str = "Mark one with @Primary, or select one with a Qualifier.";

/// Return each parameter of a pod with its state and the names of the pods it receives.
fn states<'g>(graph: &'g PodGraph, pod: &str) -> Vec<(&'g str, DependencyState, Vec<&'g str>)> {
    let owner = graph
        .pods
        .iter()
        .find(|p| p.name == pod)
        .expect("the pod exists");
    owner
        .dependencies
        .iter()
        .map(|d| {
            let chosen = d
                .chosen
                .iter()
                .map(|c| graph.pods[*c].name.as_str())
                .collect();
            (d.name.as_str(), d.state, chosen)
        })
        .collect()
}

fn names<'g>(pods: &[&'g spakky_analyzer::pods::PodInfo]) -> Vec<&'g str> {
    pods.iter().map(|pod| pod.name.as_str()).collect()
}

#[test]
fn analyze_expect_class_and_function_pods_with_stereotypes() {
    let graph = Project::write().pods();

    let found: BTreeSet<(&str, &str)> = graph
        .pods
        .iter()
        .map(|pod| (pod.name.as_str(), pod.stereotype.as_str()))
        .collect();
    assert_eq!(
        found,
        BTreeSet::from([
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
        ])
    );
    let kind = |name: &str| {
        graph
            .pods
            .iter()
            .find(|pod| pod.name == name)
            .map(|pod| pod.kind)
    };
    assert_eq!(kind("audit_log"), Some(PodKind::Function));
    assert_eq!(kind("LendBookUseCase"), Some(PodKind::Class));
}

#[test]
fn analyze_with_project_stereotype_expect_pod_with_its_parameters() {
    let graph = Project::write().pods();

    let pods: Vec<&str> = graph.pods.iter().map(|pod| pod.name.as_str()).collect();
    assert!(pods.contains(&"CardGateway") && pods.contains(&"PayFineWorkflow"));
    for declared in ["Gateway", "PaymentGateway", "Workflow", "IPaymentGateway"] {
        assert!(!pods.contains(&declared));
    }
    assert_eq!(
        states(&graph, "PayFineWorkflow"),
        [
            ("gateway", DependencyState::Ambiguous, vec![]),
            ("receipt", DependencyState::Ambiguous, vec![]),
            ("ledger", DependencyState::Ambiguous, vec![]),
        ]
    );
}

#[test]
fn analyze_expect_reason_each_pod_was_chosen() {
    let graph = Project::write().pods();
    let owner = graph
        .pods
        .iter()
        .find(|p| p.name == "LendBookUseCase")
        .expect("the use case");

    let reasons: Vec<(&str, ChoiceReason)> = owner
        .dependencies
        .iter()
        .map(|d| (d.name.as_str(), d.reason))
        .collect();
    assert_eq!(
        reasons,
        [
            ("loans", ChoiceReason::Primary),
            ("notifier", ChoiceReason::NotChosen),
            ("clock", ChoiceReason::NotChosen),
            ("bus", ChoiceReason::NotChosen),
            ("notifiers", ChoiceReason::NotChosen),
            ("picked", ChoiceReason::NotChosen),
            ("sms", ChoiceReason::Name),
            ("audit", ChoiceReason::OnlyCandidate),
            ("later", ChoiceReason::NotChosen),
        ]
    );
}

#[test]
fn analyze_expect_each_parameter_resolved_like_the_container() {
    let graph = Project::write().pods();

    assert_eq!(
        states(&graph, "LendBookUseCase"),
        [
            (
                "loans",
                DependencyState::Resolved,
                vec!["CachedLoanRepository"]
            ),
            ("notifier", DependencyState::Ambiguous, vec![]),
            ("clock", DependencyState::Missing, vec![]),
            ("bus", DependencyState::External, vec![]),
            (
                "notifiers",
                DependencyState::Collection,
                vec!["EmailNotifier", "SmsNotifier"]
            ),
            ("picked", DependencyState::Qualified, vec![]),
            ("sms", DependencyState::Resolved, vec!["SmsNotifier"]),
            ("audit", DependencyState::Resolved, vec!["audit_log"]),
            ("later", DependencyState::External, vec![]),
        ]
    );
}

#[test]
fn analyze_with_inherited_constructor_expect_base_parameters() {
    let graph = Project::write().pods();

    let handler = states(&graph, "ReminderHandler");
    assert_eq!(
        handler[0],
        ("lend", DependencyState::Resolved, vec!["LendBookUseCase"])
    );
}

#[test]
fn targets_on_parameter_expect_candidate_pods() {
    let graph = Project::write().pods();

    let targets = graph.targets(LENDING_FILE, line_of("loans: ILoanRepository,"), 10);

    assert_eq!(
        targets.into_iter().collect::<Vec<_>>(),
        [
            place(LENDING_FILE, line_of("class SqlLoanRepository")),
            place(LENDING_FILE, line_of("class CachedLoanRepository")),
        ]
    );
}

#[test]
fn targets_on_pod_expect_parameters_it_is_injected_into() {
    let graph = Project::write().pods();

    let targets = graph.targets(LENDING_FILE, line_of("class CachedLoanRepository"), 0);

    assert_eq!(
        targets.into_iter().collect::<Vec<_>>(),
        [
            place(LENDING_FILE, line_of("def audit_log(")),
            place(LENDING_FILE, line_of("loans: ILoanRepository,")),
        ]
    );
}

#[test]
fn targets_with_two_parameters_on_a_line_expect_the_one_under_the_cursor() {
    let graph = Project::write().pods();
    let text = "    def __init__(self, lend: LendBookUseCase, bus: IAsyncEventBus)";
    let line = line_of("def __init__(self, lend: LendBookUseCase, bus");
    let column = u32::try_from(text.find("lend").expect("the parameter")).expect("fits");

    assert_eq!(
        graph
            .targets(LENDING_FILE, line, column)
            .into_iter()
            .collect::<Vec<_>>(),
        [place(LENDING_FILE, line_of("class LendBookUseCase"))]
    );
    assert!(graph.targets("contracts.py", 1, 0).is_empty());
}

#[test]
fn lenses_expect_injection_count_and_chosen_pod() {
    let graph = Project::write().pods();
    let lenses = graph.lenses(LENDING_FILE, true);
    let titles: Vec<(u32, &str)> = lenses
        .iter()
        .map(|lens| (lens.place.line, lens.title.as_str()))
        .collect();

    for expected in [
        (
            line_of("class CachedLoanRepository"),
            "pod: injected into 2 places",
        ),
        (
            line_of("class LendBookUseCase"),
            "pod: injected into 1 place",
        ),
        (
            line_of("loans: ILoanRepository,"),
            "loans ← CachedLoanRepository",
        ),
        (
            line_of("notifier: INotifier,"),
            "notifier ← 2 pods, none chosen",
        ),
        (line_of("clock: IClock,"), "clock ← no pod"),
        (
            line_of("bus: IAsyncEventBus,"),
            "bus ← IAsyncEventBus, provided outside this workspace",
        ),
        (
            line_of("notifiers: list[INotifier],"),
            "notifiers ← all 2 pods of INotifier",
        ),
        (
            line_of("picked: Annotated"),
            "picked ← one of 2 pods, chosen by its Qualifier",
        ),
    ] {
        assert!(titles.contains(&expected), "missing {expected:?}");
    }
    assert!(graph.lenses("contracts.py", true).is_empty());
}

#[test]
fn findings_expect_ambiguous_missing_and_cycle() {
    let graph = Project::write().pods();
    let findings: BTreeSet<(String, u32, &str, String)> = graph
        .findings()
        .into_iter()
        .map(|f| (f.place.path, f.place.line, f.severity.name(), f.message))
        .collect();

    let ambiguous = |file: &str, line: u32, requested: &str, pods: &str| {
        let message = format!("2 pods provide {requested} ({pods}). {AMBIGUOUS_ADVICE}");
        (file.to_owned(), line, "error", message)
    };
    let cycle = |line: u32| {
        let message = "Pod dependency cycle: Shelf -> Catalog -> Shelf.".to_owned();
        (LENDING_FILE.to_owned(), line, "error", message)
    };
    let shared = line_in("self, gateway: IPaymentGateway", PAYMENTS);
    assert_eq!(
        findings,
        BTreeSet::from([
            ambiguous(
                LENDING_FILE,
                line_of("notifier: INotifier,"),
                "INotifier",
                "EmailNotifier, SmsNotifier"
            ),
            (
                LENDING_FILE.to_owned(),
                line_of("clock: IClock,"),
                "warning",
                "No pod in this workspace provides IClock.".to_owned()
            ),
            cycle(line_of("catalog: \"Catalog\"")),
            cycle(line_of("shelf: Shelf")),
            ambiguous(
                PAYMENTS_FILE,
                shared,
                "IPaymentGateway",
                "CardGateway, BankGateway"
            ),
            ambiguous(
                PAYMENTS_FILE,
                shared,
                "Receipt",
                "paper_receipt, mail_receipt"
            ),
            ambiguous(PAYMENTS_FILE, shared, "ILedger", "PaperLedger, CloudLedger"),
            ambiguous(
                FINES_FILE,
                line_in("table: IFineTable", FINES),
                "IFineTable",
                "LocalFineTable, RemoteFineTable"
            ),
        ])
    );
}

#[test]
fn findings_expect_ambiguous_finding_names_its_parameter() {
    let findings = Project::write().pods().findings();
    let parameter = |start: &str| {
        let finding = findings
            .iter()
            .find(|f| f.message.starts_with(start))
            .expect("the finding");
        finding.parameter.clone()
    };

    assert_eq!(
        parameter("2 pods provide Receipt"),
        Some(("payments.PayFineWorkflow".to_owned(), "receipt".to_owned()))
    );
    assert_eq!(parameter("No pod in this workspace provides IClock."), None);
}

#[test]
fn tree_expect_dependencies_and_users_of_each_pod() {
    let tree = Project::write().pods().tree();
    let pod = |name: &str| {
        let pods = tree.as_array().expect("a list of pods");
        pods.iter()
            .find(|pod| pod["name"] == name)
            .expect("the pod")
            .clone()
    };

    let cached = pod("CachedLoanRepository");
    assert_eq!(cached["primary"], true);
    assert_eq!(
        cached["injectedInto"],
        json!([
            {
                "id": "lending.audit_log",
                "name": "audit_log",
                "parameter": "loans",
                "place": {"path": LENDING_FILE, "line": line_of("def audit_log(")},
            },
            {
                "id": "lending.LendBookUseCase",
                "name": "LendBookUseCase",
                "parameter": "loans",
                "place": {"path": LENDING_FILE, "line": line_of("loans: ILoanRepository,")},
            },
        ])
    );
    assert_eq!(
        pod("audit_log")["dependencies"],
        json!([{
            "name": "loans",
            "type": "ILoanRepository",
            "state": "resolved",
            "place": {"path": LENDING_FILE, "line": line_of("def audit_log(")},
            "pods": [{
                "id": "lending.CachedLoanRepository",
                "name": "CachedLoanRepository",
                "place": {"path": LENDING_FILE, "line": line_of("class CachedLoanRepository")},
            }],
        }])
    );
}

#[test]
fn hover_on_parameter_expect_chosen_pod_and_reason() {
    let graph = Project::write().pods();
    let cached = format!(
        "**CachedLoanRepository** (`lending.py:{}`, primary)",
        line_of("class CachedLoan")
    );
    let sql = format!(
        "**SqlLoanRepository** (`lending.py:{}`)",
        line_of("class SqlLoan")
    );
    let sms = format!(
        "**SmsNotifier** (`lending.py:{}`)",
        line_of("class SmsNotifier")
    );
    let email = format!(
        "**EmailNotifier** (`lending.py:{}`)",
        line_of("class EmailNotifier")
    );

    assert_eq!(
        graph.hover(LENDING_FILE, line_of("loans: ILoanRepository,"), 8),
        Some(format!(
            "**loans**: `ILoanRepository`\n\nInjects {cached}: it is the only `@Primary` among the 2 pods that provide `ILoanRepository`.\n\nCandidates:\n- {sql}\n- {cached}"
        ))
    );
    assert_eq!(
        graph.hover(LENDING_FILE, line_of("sms: INotifier,"), 8),
        Some(format!(
            "**sms**: `INotifier`\n\nInjects {sms}: its pod name equals the parameter name `sms`, among the 2 pods that provide `INotifier`.\n\nCandidates:\n- {email}\n- {sms}"
        ))
    );
    assert_eq!(
        graph.hover(LENDING_FILE, line_of("audit: \"AuditLog\","), 8),
        Some(format!(
            "**audit**: `AuditLog`\n\nInjects **audit_log** (`lending.py:{}`): it is the only pod that provides `AuditLog`.",
            line_of("def audit_log(")
        ))
    );
}

#[test]
fn hover_on_parameter_without_one_pod_expect_what_happens_instead() {
    let graph = Project::write().pods();
    let candidates = format!(
        "Candidates:\n- **EmailNotifier** (`lending.py:{}`)\n- **SmsNotifier** (`lending.py:{}`)",
        line_of("class EmailNotifier"),
        line_of("class SmsNotifier")
    );
    let hover = |text: &str| graph.hover(LENDING_FILE, line_of(text), 8);

    assert_eq!(
        hover("notifier: INotifier,"),
        Some(format!(
            "**notifier**: `INotifier`\n\nAmbiguous: 2 pods provide `INotifier` and the container cannot choose one. It takes the only `@Primary`, or else the pod whose name equals the parameter name.\n\n{candidates}"
        ))
    );
    assert_eq!(
        hover("notifiers: list[INotifier],"),
        Some(format!(
            "**notifiers**: `INotifier`\n\nInjects all 2 pods that provide `INotifier`, as a collection.\n\n{candidates}"
        ))
    );
    assert_eq!(
        hover("picked: Annotated"),
        Some(format!(
            "**picked**: `INotifier`\n\nIts `Qualifier` chooses one of the 2 pods that provide `INotifier` when the application starts.\n\n{candidates}"
        ))
    );
    assert_eq!(
        hover("clock: IClock,").as_deref(),
        Some("**clock**: `IClock`\n\nMissing: no pod in this workspace provides `IClock`.")
    );
    assert_eq!(
        hover("bus: IAsyncEventBus,").as_deref(),
        Some("**bus**: `IAsyncEventBus`\n\n`IAsyncEventBus` is provided outside this workspace.")
    );
}

#[test]
fn hover_on_pod_expect_stereotype_provided_types_and_injections() {
    let graph = Project::write().pods();
    let hover = |text: &str| graph.hover(LENDING_FILE, line_of(text), 0);

    assert_eq!(
        hover("class CachedLoanRepository"),
        Some(format!(
            "**CachedLoanRepository**: `Repository` pod, primary\n\nProvides: `ABC`, `CachedLoanRepository`, `ILoanRepository`\n\nInjected into 2 places:\n- audit_log(loans) — `lending.py:{}`\n- LendBookUseCase(loans) — `lending.py:{}`",
            line_of("def audit_log("),
            line_of("loans: ILoanRepository,")
        ))
    );
    assert_eq!(
        hover("class EmailNotifier"),
        Some(format!(
            "**EmailNotifier**: `Pod` pod\n\nProvides: `ABC`, `EmailNotifier`, `INotifier`\n\nInjected into 1 place:\n- LendBookUseCase(notifiers) — `lending.py:{}`",
            line_of("notifiers: list")
        ))
    );
    assert_eq!(
        hover("class ReminderHandler").as_deref(),
        Some(
            "**ReminderHandler**: `EventHandler` pod\n\nProvides: `BaseHandler`, `ReminderHandler`\n\nInjected into 0 places."
        )
    );
    assert_eq!(hover("class IClock"), None);
}

#[test]
fn hover_on_shared_line_expect_parameter_under_cursor_else_pod_else_all() {
    let graph = Project::write().pods();
    let function_line = "def audit_log(loans: ILoanRepository) -> AuditLog:";
    let shared_line = "        self, gateway: IPaymentGateway, receipt: Receipt, ledger: ILedger";
    let column = |line: &str, text: &str| {
        u32::try_from(line.find(text).expect("the text is on the line")).expect("fits")
    };

    let on_parameter = graph.hover(
        LENDING_FILE,
        line_of(function_line),
        column(function_line, "loans"),
    );
    let on_name = graph.hover(LENDING_FILE, line_of(function_line), 4);
    let shared = line_in(shared_line, PAYMENTS);
    let on_receipt = graph.hover(PAYMENTS_FILE, shared, column(shared_line, "receipt"));
    let beside = graph.hover(PAYMENTS_FILE, shared, 0);

    assert!(
        on_parameter
            .expect("a parameter hover")
            .starts_with("**loans**")
    );
    assert!(
        on_name
            .expect("a pod hover")
            .starts_with("**audit_log**: `Pod` pod")
    );
    let on_receipt = on_receipt.expect("a parameter hover");
    assert!(on_receipt.starts_with("**receipt**: `Receipt`"));
    assert_eq!(on_receipt.matches("---").count(), 0);
    assert_eq!(
        beside
            .expect("every parameter")
            .matches("\n\n---\n\n")
            .count(),
        2
    );
}

#[test]
fn symbols_expect_pods_whose_name_contains_the_query() {
    let graph = Project::write().pods();

    assert_eq!(
        names(&graph.symbols("GATEWAY"))
            .into_iter()
            .collect::<BTreeSet<_>>(),
        BTreeSet::from(["CardGateway", "BankGateway"])
    );
    assert_eq!(names(&graph.symbols("audit")), ["audit_log"]);
    assert_eq!(graph.symbols("").len(), graph.pods.len());
    assert!(graph.symbols("no such pod").is_empty());
}

#[test]
fn primary_fixes_expect_class_candidates_of_an_ambiguous_parameter() {
    let graph = Project::write().pods();

    let fixes = graph.primary_fixes("lending.LendBookUseCase", "notifier");

    assert_eq!(names(&fixes), ["EmailNotifier", "SmsNotifier"]);
    assert_eq!(
        fixes[0].mark_primary,
        [Insertion {
            place: place(LENDING_FILE, line_of("@Pod(name=\"email\")")),
            text: "@Primary()\n".to_owned(),
        }]
    );
}

#[test]
fn primary_fixes_without_import_expect_import_after_the_last_import() {
    let graph = Project::write().pods();

    let fixes = graph.primary_fixes("fines.FineCalculator", "table");

    assert_eq!(
        fixes[1].mark_primary,
        [
            Insertion {
                place: place(
                    FINES_FILE,
                    line_in("from stereotypes import Gateway", FINES) + 1
                ),
                text: PRIMARY_IMPORT.to_owned(),
            },
            Insertion {
                place: place(FINES_FILE, line_in("class RemoteFineTable", FINES) - 1),
                text: "@Primary()\n".to_owned(),
            },
        ]
    );
}

#[test]
fn primary_fixes_with_aliased_import_expect_the_alias() {
    let graph = Project::write().pods();

    let fixes = graph.primary_fixes("payments.PayFineWorkflow", "gateway");

    assert_eq!(names(&fixes), ["CardGateway", "BankGateway"]);
    assert_eq!(
        fixes[0].mark_primary,
        [Insertion {
            place: place(PAYMENTS_FILE, line_in("class CardGateway", PAYMENTS) - 1),
            text: "@Preferred()\n".to_owned(),
        }]
    );
}

#[test]
fn primary_fixes_expect_nothing_when_primary_cannot_settle_it() {
    let graph = Project::write().pods();

    assert!(
        graph
            .primary_fixes("payments.PayFineWorkflow", "receipt")
            .is_empty()
    );
    assert!(
        graph
            .primary_fixes("payments.PayFineWorkflow", "ledger")
            .is_empty()
    );
    assert!(
        graph
            .primary_fixes("lending.LendBookUseCase", "loans")
            .is_empty()
    );
    assert!(
        graph
            .primary_fixes("lending.LendBookUseCase", "no_such_parameter")
            .is_empty()
    );
    assert!(graph.primary_fixes("", "").is_empty());
}

const CLOCK_PORT: &str = "from abc import ABC\n\n\nclass IClock(ABC): ...\n";
const CLOCK_APP: &str = "\
from spakky.core.pod.annotations.pod import Pod
from spakky.core.stereotype.usecase import UseCase

from app.ports import IClock


@Pod()
class SystemClock(IClock): ...


@UseCase()
class DailyReport:
    def __init__(self, clock: IClock) -> None:
        self.clock = clock
";
const CLOCK_TEST: &str = "\
from spakky.core.pod.annotations.pod import Pod

from app.ports import IClock


@Pod()
class FrozenClock(IClock): ...


@Pod()
class ReportProbe:
    def __init__(self, clock: IClock) -> None:
        self.clock = clock


@Pod()
class Ping:
    def __init__(self, pong: \"Pong\") -> None:
        self.pong = pong


@Pod()
class Pong:
    def __init__(self, ping: Ping) -> None:
        self.ping = ping
";

/// An application with one clock and a test that registers a fake clock of its own.
fn clock_project() -> (std::path::PathBuf, PodGraph) {
    let root = std::env::temp_dir().join(format!("spakky-analyzer-clock-{}", std::process::id()));
    for (directory, file, text) in [
        ("app", "ports.py", CLOCK_PORT),
        ("app", "reports.py", CLOCK_APP),
        ("tests", "test_reports.py", CLOCK_TEST),
    ] {
        std::fs::create_dir_all(root.join(directory)).expect("create a project directory");
        std::fs::write(root.join(directory).join(file), text).expect("write a project file");
    }
    let modules = spakky_analyzer::source::load(&root, None).expect("load the project");
    let graph = PodGraph::analyze(&spakky_analyzer::symbols::SymbolTable::new(&modules));
    (root, graph)
}

#[test]
fn test_pods_expect_not_candidates_for_application_code_and_no_findings() {
    let (root, graph) = clock_project();
    std::fs::remove_dir_all(&root).expect("remove the project");

    let dependency = |name: &str| {
        let pod = graph
            .pods
            .iter()
            .find(|pod| pod.name == name)
            .expect("the pod is declared");
        pod.dependencies[0].clone()
    };
    let names = |indexes: &[usize]| -> Vec<&str> {
        indexes
            .iter()
            .map(|i| graph.pods[*i].name.as_str())
            .collect()
    };

    let report = dependency("DailyReport");
    assert_eq!(report.state, DependencyState::Resolved);
    assert_eq!(report.reason, ChoiceReason::OnlyCandidate);
    assert_eq!(names(&report.candidates), ["SystemClock"]);

    let probe = dependency("ReportProbe");
    assert_eq!(probe.state, DependencyState::Ambiguous);
    assert_eq!(names(&probe.candidates), ["SystemClock", "FrozenClock"]);

    assert_eq!(graph.cycles().len(), 1);
    assert!(graph.findings().is_empty());
}

#[test]
fn is_test_code_expect_tests_examples_and_test_files_only() {
    let place = |path: &str| spakky_analyzer::places::Place {
        path: path.to_owned(),
        line: 1,
    };

    for path in [
        "tests/test_reports.py",
        "core/spakky-agent/tests/unit/fakes.py",
        "core/spakky-agent/examples/code_assistant_demo.py",
        "app/test_reports.py",
        "app/reports_test.py",
        "app/conftest.py",
        "apps/billing/src/billing/conftest.py",
        "apps/billing/src/billing/tests/fakes.py",
    ] {
        assert!(place(path).is_test_code(), "{path} is test code");
    }
    for path in [
        "app/reports.py",
        "app/contest.py",
        "apps/billing/src/billing/usecase/send_invoice_test.py",
        "apps/billing/src/billing/test_mode.py",
        "latest/reports.py",
        "reports.py",
    ] {
        assert!(!place(path).is_test_code(), "{path} is application code");
    }
}

#[test]
fn lenses_without_parameters_expect_only_pod_lenses() {
    let graph = Project::write().pods();

    let lenses = graph.lenses(LENDING_FILE, false);

    assert!(!lenses.is_empty());
    for lens in &lenses {
        assert!(lens.title.starts_with("pod: "), "unexpected {}", lens.title);
    }
}

#[test]
fn hints_expect_injected_pod_after_each_parameter_of_the_workspace() {
    let graph = Project::write().pods();

    let hints = graph.hints(LENDING_FILE);

    let on = |text: &str| {
        let line = line_of(text);
        hints
            .iter()
            .find(|hint| hint.place.line == line)
            .unwrap_or_else(|| panic!("no hint on {text}"))
    };
    let loans = on("        loans: ILoanRepository,");
    assert_eq!(loans.label, "← CachedLoanRepository");
    assert_eq!(loans.column, "        loans: ILoanRepository".len() as u32);
    assert_eq!(
        loans.target.as_ref().map(|target| target.line),
        Some(line_of("class CachedLoanRepository"))
    );
    assert!(loans.tooltip.contains("Injects"));
    let notifier = on("notifier: INotifier,");
    assert_eq!(notifier.label, "← 2 pods, none chosen");
    assert_eq!(notifier.target, None);
    assert_eq!(on("clock: IClock,").label, "← no pod");
    assert_eq!(
        on("notifiers: list[INotifier],").label,
        "← all 2 pods of INotifier"
    );
    // The event bus comes from a package outside the workspace: nothing here to point at.
    let bus = line_of("        bus: IAsyncEventBus,");
    assert!(hints.iter().all(|hint| hint.place.line != bus));
    assert!(graph.hints("contracts.py").is_empty());
}

const KOREAN_PARAMETER: &str = "\
from spakky.core.pod.annotations.pod import Pod


@Pod()
class 시계:
    pass


@Pod()
class 보고서:
    def __init__(self, 시계: 시계) -> None:
        self.시계 = 시계
";

#[test]
fn hints_on_non_ascii_parameter_expect_utf16_column() {
    let root = std::env::temp_dir().join(format!("spakky-analyzer-utf16-{}", std::process::id()));
    std::fs::create_dir_all(&root).expect("create the project directory");
    std::fs::write(root.join("reports.py"), KOREAN_PARAMETER).expect("write the project file");
    let modules = spakky_analyzer::source::load(&root, None).expect("load the project");
    let graph = PodGraph::analyze(&spakky_analyzer::symbols::SymbolTable::new(&modules));
    std::fs::remove_dir_all(&root).expect("remove the project");

    let hints = graph.hints("reports.py");

    assert_eq!(hints.len(), 1);
    assert_eq!(hints[0].label, "← 시계");
    assert_eq!(
        hints[0].column,
        "    def __init__(self, 시계: 시계".encode_utf16().count() as u32
    );
}

const SERVICE_POD: &str = "\
from spakky.core.pod.annotations.pod import Pod


@Pod()
class Ledger:
    pass
";

#[test]
fn service_expect_nearest_directory_with_pyproject_else_first_directory() {
    let root =
        std::env::temp_dir().join(format!("spakky-analyzer-services-{}", std::process::id()));
    for (directory, project) in [
        ("apps/billing/src/billing", Some("apps/billing")),
        ("apps/billing/tests", None),
        ("apps/audit/src/audit", Some("apps/audit")),
        ("scripts/tools", None),
    ] {
        std::fs::create_dir_all(root.join(directory)).expect("create a project directory");
        std::fs::write(root.join(directory).join("ledger.py"), SERVICE_POD)
            .expect("write a project file");
        if let Some(project) = project {
            std::fs::write(root.join(project).join("pyproject.toml"), "[project]\n")
                .expect("write a pyproject.toml");
        }
    }
    // The workspace's own pyproject.toml names no service.
    std::fs::write(root.join("pyproject.toml"), "[project]\n").expect("write a pyproject.toml");
    std::fs::write(root.join("ledger.py"), SERVICE_POD).expect("write a project file");
    let modules = spakky_analyzer::source::load(&root, None).expect("load the project");
    let graph = PodGraph::analyze(&spakky_analyzer::symbols::SymbolTable::new(&modules));
    std::fs::remove_dir_all(&root).expect("remove the project");

    let services: Vec<(&str, &str)> = graph
        .pods
        .iter()
        .map(|pod| (pod.place.path.as_str(), pod.service.as_str()))
        .collect();

    assert_eq!(
        services,
        [
            ("apps/audit/src/audit/ledger.py", "apps/audit"),
            ("apps/billing/src/billing/ledger.py", "apps/billing"),
            ("apps/billing/tests/ledger.py", "apps/billing"),
            ("ledger.py", "(shared)"),
            ("scripts/tools/ledger.py", "scripts"),
        ]
    );
    let tree = graph.tree();
    let tests: Vec<bool> = tree
        .as_array()
        .expect("a list of pods")
        .iter()
        .map(|pod| pod["test"].as_bool().expect("a test flag"))
        .collect();
    assert_eq!(tests, [false, false, true, false, false]);
}

const INHERITED_BASE: &str = "\
from spakky.core.pod.annotations.pod import Pod


@Pod()
class Clock:
    pass


class Report:
    def __init__(self, clock: Clock) -> None:
        self.clock = clock
";

const INHERITED_PODS: &str = "\
from spakky.core.pod.annotations.pod import Pod

from base import Report


@Pod()
class DailyReport(Report):
    pass


@Pod()
class WeeklyReport(Report):
    pass
";

#[test]
fn hints_on_inherited_constructor_expect_one_hint_in_the_base_file() {
    let root =
        std::env::temp_dir().join(format!("spakky-analyzer-inherited-{}", std::process::id()));
    std::fs::create_dir_all(&root).expect("create the project directory");
    std::fs::write(root.join("base.py"), INHERITED_BASE).expect("write the base file");
    std::fs::write(root.join("reports.py"), INHERITED_PODS).expect("write the pods file");
    let modules = spakky_analyzer::source::load(&root, None).expect("load the project");
    let graph = PodGraph::analyze(&spakky_analyzer::symbols::SymbolTable::new(&modules));
    std::fs::remove_dir_all(&root).expect("remove the project");

    let in_base = graph.hints("base.py");

    assert_eq!(in_base.len(), 1);
    assert_eq!(in_base[0].label, "← Clock");
    assert_eq!(in_base[0].place.line, 10);
    assert!(graph.hints("reports.py").is_empty());
}

const LEDGER_PORT: &str = "\
from abc import ABC

from spakky.core.pod.annotations.pod import Pod


class ILedger(ABC): ...


@Pod()
class Audit:
    def __init__(self, ledger: ILedger) -> None:
        self.ledger = ledger
";
const BILLING_LEDGER: &str = "\
from spakky.core.pod.annotations.pod import Pod
from spakky.core.stereotype.usecase import UseCase

from shop_ports.ledger import ILedger


@Pod()
class BillingLedger(ILedger): ...


@UseCase()
class Charge:
    def __init__(self, ledger: ILedger) -> None:
        self.ledger = ledger
";
const REFUND_LEDGER: &str = "\
from spakky.core.pod.annotations.pod import Pod
from spakky.core.stereotype.usecase import UseCase

from shop_ports.ledger import ILedger


@Pod()
class RefundLedger(ILedger): ...


@UseCase()
class Refund:
    def __init__(self, ledger: ILedger) -> None:
        self.ledger = ledger
";
const SECOND_REFUND_LEDGER: &str = "\
from spakky.core.pod.annotations.pod import Pod

from shop_ports.ledger import ILedger


@Pod()
class ArchivedRefundLedger(ILedger): ...
";

/// Two applications that each provide the ledger of a library both depend on.
fn ledger_workspace(label: &str, extra: &[(&str, &str, &str)]) -> (std::path::PathBuf, PodGraph) {
    let root = std::env::temp_dir().join(format!(
        "spakky-analyzer-ledger-{label}-{}",
        std::process::id()
    ));
    let files = [
        (
            "libs/ports",
            "pyproject.toml",
            "[project]\nname = \"shop-ports\"\n",
        ),
        ("libs/ports/shop_ports", "ledger.py", LEDGER_PORT),
        (
            "apps/billing",
            "pyproject.toml",
            "[project]\nname = \"billing\"\ndependencies = [\"shop-ports>=1.0\"]\n",
        ),
        ("apps/billing/billing", "ledger.py", BILLING_LEDGER),
        (
            "apps/refund",
            "pyproject.toml",
            "[project]\nname = \"refund\"\ndependencies = [\"Shop_Ports[fast] ; python_version > '3.12'\"]\n",
        ),
        ("apps/refund/refund", "ledger.py", REFUND_LEDGER),
    ];
    for (directory, file, text) in files.iter().chain(extra) {
        std::fs::create_dir_all(root.join(directory)).expect("create a project directory");
        std::fs::write(root.join(directory).join(file), text).expect("write a project file");
    }
    let modules = spakky_analyzer::source::load(&root, None).expect("load the workspace");
    let table = spakky_analyzer::symbols::SymbolTable::new(&modules);
    let projects = spakky_analyzer::projects::Projects::read(&root);
    let graph = PodGraph::analyze_within(&table, &projects);
    std::fs::remove_dir_all(&root).expect("remove the workspace");
    (root, graph)
}

fn first_dependency(graph: &PodGraph, pod: &str) -> (DependencyState, ChoiceReason, Vec<String>) {
    let dependency = &graph
        .pods
        .iter()
        .find(|candidate| candidate.name == pod)
        .expect("the pod is declared")
        .dependencies[0];
    let shown = if dependency.chosen.is_empty() {
        &dependency.candidates
    } else {
        &dependency.chosen
    };
    let names = shown.iter().map(|i| graph.pods[*i].name.clone()).collect();
    (dependency.state, dependency.reason, names)
}

#[test]
fn analyze_within_expect_each_application_to_inject_its_own_pod() {
    let (_, graph) = ledger_workspace("apart", &[]);

    assert_eq!(
        first_dependency(&graph, "Charge"),
        (
            DependencyState::Resolved,
            ChoiceReason::OnlyCandidate,
            vec!["BillingLedger".to_owned()]
        )
    );
    assert_eq!(
        first_dependency(&graph, "Refund"),
        (
            DependencyState::Resolved,
            ChoiceReason::OnlyCandidate,
            vec!["RefundLedger".to_owned()]
        )
    );
    assert!(graph.findings().is_empty());
}

#[test]
fn analyze_within_with_library_pod_expect_one_pod_per_application() {
    let (_, graph) = ledger_workspace("library", &[]);

    assert_eq!(
        first_dependency(&graph, "Audit"),
        (
            DependencyState::Resolved,
            ChoiceReason::Application,
            vec!["BillingLedger".to_owned(), "RefundLedger".to_owned()]
        )
    );
    let hints = graph.hints("libs/ports/shop_ports/ledger.py");
    assert_eq!(hints.len(), 1);
    assert_eq!(hints[0].label, "← one of 2 pods, by application");
    assert_eq!(hints[0].target, None);
    assert!(
        hints[0]
            .tooltip
            .contains("Each application injects its own pod of `ILedger`: **BillingLedger**")
    );
}

#[test]
fn analyze_within_with_two_pods_in_one_application_expect_ambiguous_there_only() {
    let (_, graph) = ledger_workspace(
        "twice",
        &[("apps/refund/refund", "archive.py", SECOND_REFUND_LEDGER)],
    );

    assert_eq!(
        first_dependency(&graph, "Charge").0,
        DependencyState::Resolved
    );
    let expected = vec!["ArchivedRefundLedger".to_owned(), "RefundLedger".to_owned()];
    assert_eq!(
        first_dependency(&graph, "Refund"),
        (
            DependencyState::Ambiguous,
            ChoiceReason::NotChosen,
            expected.clone()
        )
    );
    assert_eq!(
        first_dependency(&graph, "Audit"),
        (
            DependencyState::Ambiguous,
            ChoiceReason::NotChosen,
            expected
        )
    );
}

#[test]
fn analyze_with_several_projects_expect_one_container_for_the_workspace() {
    let root = std::env::temp_dir().join(format!(
        "spakky-analyzer-ledger-whole-{}",
        std::process::id()
    ));
    for (directory, file, text) in [
        ("libs/ports/shop_ports", "ledger.py", LEDGER_PORT),
        ("apps/billing/billing", "ledger.py", BILLING_LEDGER),
        ("apps/refund/refund", "ledger.py", REFUND_LEDGER),
    ] {
        std::fs::create_dir_all(root.join(directory)).expect("create a project directory");
        std::fs::write(root.join(directory).join(file), text).expect("write a project file");
    }
    let modules = spakky_analyzer::source::load(&root, None).expect("load the workspace");
    let table = spakky_analyzer::symbols::SymbolTable::new(&modules);
    let projects = spakky_analyzer::projects::Projects::read(&root);
    let graph = PodGraph::analyze_within(&table, &projects);
    std::fs::remove_dir_all(&root).expect("remove the workspace");

    assert_eq!(
        first_dependency(&graph, "Charge").0,
        DependencyState::Ambiguous
    );
}

#[test]
fn analyze_within_with_no_application_holding_a_pod_expect_the_whole_workspace() {
    // apps/payout의 pyproject.toml이 shop-ports 의존을 적지 않아도, 전처럼 그 pod를 찾는다.
    let (_, graph) = ledger_workspace(
        "undeclared",
        &[
            (
                "apps/payout",
                "pyproject.toml",
                "[project]\nname = \"payout\"\n",
            ),
            (
                "apps/payout/payout",
                "audit.py",
                "from spakky.core.pod.annotations.pod import Pod\n\nfrom shop_ports.ledger import Audit\n\n\n@Pod()\nclass Payout:\n    def __init__(self, audit: Audit) -> None:\n        self.audit = audit\n",
            ),
        ],
    );

    assert_eq!(
        first_dependency(&graph, "Payout"),
        (
            DependencyState::Resolved,
            ChoiceReason::OnlyCandidate,
            vec!["Audit".to_owned()]
        )
    );
    assert!(graph.findings().is_empty());
}

#[test]
fn analyze_within_with_a_test_project_over_the_applications_expect_them_apart() {
    let (_, graph) = ledger_workspace(
        "e2e",
        &[(
            "tests/e2e",
            "pyproject.toml",
            "[project]\nname = \"e2e\"\ndependencies = [\"billing\", \"refund\"]\n",
        )],
    );

    assert_eq!(
        first_dependency(&graph, "Charge").0,
        DependencyState::Resolved
    );
    assert_eq!(
        first_dependency(&graph, "Refund").0,
        DependencyState::Resolved
    );
    assert!(graph.findings().is_empty());
}

const AUDIT_OWNER: &str = "\
from spakky.core.pod.annotations.pod import Pod

from shop_ports.ledger import ILedger


@Pod()
class MemoryLedger(ILedger): ...


@Pod()
class NullLedger(ILedger): ...
";
const PRIMARY_LEDGER: &str = "\
from spakky.core.pod.annotations.pod import Pod
from spakky.core.pod.annotations.primary import Primary

from shop_ports.ledger import ILedger


@Primary()
@Pod()
class FileLedger(ILedger): ...
";

#[test]
fn analyze_within_with_primary_in_a_project_no_application_declares_expect_it_chosen() {
    // 루트 pyproject.toml이 라이브러리들을 묶는 애플리케이션이면 분석기는 그 관계를 읽지 않는다.
    // 그래도 전처럼 다른 프로젝트의 @Primary를 고른다.
    let (_, graph) = ledger_workspace(
        "primary",
        &[
            ("apps/billing/billing", "defaults.py", AUDIT_OWNER),
            (
                "libs/infra",
                "pyproject.toml",
                "[project]\nname = \"infra\"\ndependencies = [\"shop-ports\"]\n",
            ),
            ("libs/infra/infra", "ledger.py", PRIMARY_LEDGER),
        ],
    );

    assert_eq!(
        first_dependency(&graph, "Charge"),
        (
            DependencyState::Resolved,
            ChoiceReason::Primary,
            vec!["FileLedger".to_owned()]
        )
    );
    assert!(graph.findings().is_empty());
    let charge = graph
        .pods
        .iter()
        .find(|pod| pod.name == "Charge")
        .expect("the pod is declared");
    let dependency = &charge.dependencies[0];
    assert!(dependency.candidates.contains(&dependency.chosen[0]));
    assert_eq!(dependency.candidates.len(), 5);
}

#[test]
fn analyze_within_with_one_pod_chosen_by_different_rules_expect_no_single_reason() {
    let (_, graph) = ledger_workspace(
        "rules",
        &[
            ("libs/ports/shop_ports", "file_ledger.py", PRIMARY_LEDGER),
            (
                "apps/payout",
                "pyproject.toml",
                "[project]\nname = \"payout\"\ndependencies = [\"shop-ports\"]\n",
            ),
        ],
    );

    // apps/payout에는 FileLedger뿐이고, apps/billing과 apps/refund에서는 @Primary라서 고른다.
    assert_eq!(
        first_dependency(&graph, "Audit"),
        (
            DependencyState::Resolved,
            ChoiceReason::NotChosen,
            vec!["FileLedger".to_owned()]
        )
    );
}

#[test]
fn findings_with_a_loop_through_two_applications_expect_no_cycle() {
    let root = std::env::temp_dir().join(format!("spakky-analyzer-loop-{}", std::process::id()));
    let pod = "from spakky.core.pod.annotations.pod import Pod\n";
    let files = [
        (
            "libs/ports",
            "pyproject.toml",
            "[project]\nname = \"ports\"\n".to_owned(),
        ),
        (
            "libs/ports/ports",
            "api.py",
            format!(
                "from abc import ABC\n\n{pod}\n\nclass IX(ABC): ...\n\n\nclass IY(ABC): ...\n\n\nclass IZ(ABC): ...\n\n\n@Pod()\nclass Core:\n    def __init__(self, x: IX) -> None: ...\n"
            ),
        ),
        (
            "libs/mid",
            "pyproject.toml",
            "[project]\nname = \"mid\"\ndependencies = [\"ports\"]\n".to_owned(),
        ),
        (
            "libs/mid/mid",
            "y.py",
            format!(
                "{pod}\nfrom ports.api import IY, IZ\n\n\n@Pod()\nclass YImpl(IY):\n    def __init__(self, z: IZ) -> None: ...\n"
            ),
        ),
        (
            "apps/a",
            "pyproject.toml",
            "[project]\nname = \"a\"\ndependencies = [\"mid\"]\n".to_owned(),
        ),
        (
            "apps/a/a",
            "impl.py",
            format!(
                "{pod}\nfrom ports.api import IX, IY, IZ\n\n\n@Pod()\nclass XA(IX):\n    def __init__(self, y: IY) -> None: ...\n\n\n@Pod()\nclass ZA(IZ): ...\n"
            ),
        ),
        (
            "apps/b",
            "pyproject.toml",
            "[project]\nname = \"b\"\ndependencies = [\"mid\"]\n".to_owned(),
        ),
        (
            "apps/b/b",
            "impl.py",
            format!(
                "{pod}\nfrom ports.api import IX, IZ, Core\n\n\n@Pod()\nclass XB(IX): ...\n\n\n@Pod()\nclass ZB(IZ):\n    def __init__(self, core: Core) -> None: ...\n"
            ),
        ),
    ];
    for (directory, file, text) in &files {
        std::fs::create_dir_all(root.join(directory)).expect("create a project directory");
        std::fs::write(root.join(directory).join(file), text).expect("write a project file");
    }
    let modules = spakky_analyzer::source::load(&root, None).expect("load the workspace");
    let table = spakky_analyzer::symbols::SymbolTable::new(&modules);
    let projects = spakky_analyzer::projects::Projects::read(&root);
    let graph = PodGraph::analyze_within(&table, &projects);
    std::fs::remove_dir_all(&root).expect("remove the workspace");

    // XA는 apps/a에만, ZB는 apps/b에만 있어서 두 pod를 함께 담는 컨테이너가 없다.
    assert_eq!(graph.cycles().len(), 1);
    assert!(graph.findings().is_empty());
}

/// Write a workspace, analyze it within its projects, and remove it.
fn analyzed_workspace(label: &str, files: &[(&str, &str, String)]) -> PodGraph {
    let root = std::env::temp_dir().join(format!("spakky-analyzer-{label}-{}", std::process::id()));
    for (directory, file, text) in files {
        std::fs::create_dir_all(root.join(directory)).expect("create a project directory");
        std::fs::write(root.join(directory).join(file), text).expect("write a project file");
    }
    let modules = spakky_analyzer::source::load(&root, None).expect("load the workspace");
    let table = spakky_analyzer::symbols::SymbolTable::new(&modules);
    let projects = spakky_analyzer::projects::Projects::read(&root);
    let graph = PodGraph::analyze_within(&table, &projects);
    std::fs::remove_dir_all(&root).expect("remove the workspace");
    graph
}

const POD_IMPORTS: &str = "from spakky.core.pod.annotations.pod import Pod\nfrom spakky.core.pod.annotations.primary import Primary\n";

#[test]
fn findings_with_a_loop_inside_a_shared_library_broken_by_each_application_expect_no_cycle() {
    let graph = analyzed_workspace(
        "library-loop",
        &[
            (
                "libs/l",
                "pyproject.toml",
                "[project]\nname = \"l\"\n".to_owned(),
            ),
            (
                "libs/l/l",
                "api.py",
                format!(
                    "from abc import ABC\n\n{POD_IMPORTS}\n\nclass IX(ABC): ...\n\n\nclass IZ(ABC): ...\n\n\n@Pod()\nclass Core:\n    def __init__(self, x: IX) -> None: ...\n\n\n@Pod()\nclass X1(IX):\n    def __init__(self, z: IZ) -> None: ...\n\n\n@Pod()\nclass Z1(IZ):\n    def __init__(self, core: Core) -> None: ...\n"
                ),
            ),
            (
                "apps/a",
                "pyproject.toml",
                "[project]\nname = \"a\"\ndependencies = [\"l\"]\n".to_owned(),
            ),
            (
                "apps/a/a",
                "impl.py",
                format!(
                    "{POD_IMPORTS}\nfrom l.api import IZ\n\n\n@Primary()\n@Pod()\nclass ZA(IZ): ...\n"
                ),
            ),
            (
                "apps/b",
                "pyproject.toml",
                "[project]\nname = \"b\"\ndependencies = [\"l\"]\n".to_owned(),
            ),
            (
                "apps/b/b",
                "impl.py",
                format!(
                    "{POD_IMPORTS}\nfrom l.api import IX\n\n\n@Primary()\n@Pod()\nclass XB(IX): ...\n"
                ),
            ),
        ],
    );

    // apps/a에서는 X1이 ZA를 받고, apps/b에서는 Core가 XB를 받아서 어느 컨테이너에도 순환이 없다.
    assert!(graph.findings().is_empty());
}

#[test]
fn findings_with_a_loop_through_undeclared_dependencies_expect_cycle() {
    let graph = analyzed_workspace(
        "undeclared-loop",
        &[
            (
                "libs/core",
                "pyproject.toml",
                "[project]\nname = \"core\"\n".to_owned(),
            ),
            (
                "libs/core/core",
                "api.py",
                format!(
                    "from abc import ABC\n\n{POD_IMPORTS}\n\nclass IX(ABC): ...\n\n\n@Pod()\nclass Core:\n    def __init__(self, x: IX) -> None: ...\n"
                ),
            ),
            (
                "apps/a",
                "pyproject.toml",
                "[project]\nname = \"a\"\n".to_owned(),
            ),
            (
                "apps/a/a",
                "impl.py",
                format!(
                    "{POD_IMPORTS}\nfrom core.api import IX, Core\n\n\n@Pod()\nclass XA(IX):\n    def __init__(self, core: Core) -> None: ...\n"
                ),
            ),
        ],
    );

    // apps/a가 core 의존을 적지 않아도, 작업 폴더 전체에서 고른 두 주입은 한 컨테이너의 것이다.
    let findings = graph.findings();
    assert_eq!(findings.len(), 2);
    assert!(findings[0].message.contains("Pod dependency cycle"));
}

#[test]
fn findings_with_a_loop_inside_one_application_expect_cycle() {
    let graph = analyzed_workspace(
        "application-loop",
        &[
            (
                "libs/l",
                "pyproject.toml",
                "[project]\nname = \"l\"\n".to_owned(),
            ),
            (
                "libs/l/l",
                "api.py",
                format!(
                    "{POD_IMPORTS}\n\n@Pod()\nclass Left:\n    def __init__(self, right: \"Right\") -> None: ...\n\n\n@Pod()\nclass Right:\n    def __init__(self, left: Left) -> None: ...\n"
                ),
            ),
            (
                "apps/a",
                "pyproject.toml",
                "[project]\nname = \"a\"\ndependencies = [\"l\"]\n".to_owned(),
            ),
            (
                "apps/b",
                "pyproject.toml",
                "[project]\nname = \"b\"\ndependencies = [\"l\"]\n".to_owned(),
            ),
        ],
    );

    assert_eq!(graph.findings().len(), 2);
}

#[test]
fn findings_with_a_wrapper_pod_alone_in_one_application_expect_no_cycle() {
    let graph = analyzed_workspace(
        "wrapper",
        &[
            (
                "libs/l",
                "pyproject.toml",
                "[project]\nname = \"l\"\n".to_owned(),
            ),
            (
                "libs/l/l",
                "api.py",
                format!(
                    "from abc import ABC\n\n{POD_IMPORTS}\n\nclass IX(ABC): ...\n\n\n@Pod()\nclass Caching(IX):\n    def __init__(self, inner: IX) -> None: ...\n"
                ),
            ),
            (
                "apps/a",
                "pyproject.toml",
                "[project]\nname = \"a\"\ndependencies = [\"l\"]\n".to_owned(),
            ),
            (
                "apps/a/a",
                "impl.py",
                format!(
                    "{POD_IMPORTS}\nfrom l.api import IX\n\n\n@Primary()\n@Pod()\nclass XA(IX): ...\n"
                ),
            ),
            (
                "apps/b",
                "pyproject.toml",
                "[project]\nname = \"b\"\ndependencies = [\"l\"]\n".to_owned(),
            ),
        ],
    );

    // apps/b에는 IX pod가 Caching뿐이다. Caching이 자기를 받는다고 보지 않는다.
    assert_eq!(
        first_dependency(&graph, "Caching"),
        (
            DependencyState::Resolved,
            ChoiceReason::Primary,
            vec!["XA".to_owned()]
        )
    );
    assert!(graph.findings().is_empty());
}
