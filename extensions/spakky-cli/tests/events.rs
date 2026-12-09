//! What an editor shows about the event flow at a file and line.

mod common;

use common::{CONTRACTS, LENDING, LENDING_FILE, Project, line_in, line_of, place};
use serde_json::json;
use spakky_cli::places::Severity;

#[test]
fn targets_on_publish_call_expect_receiving_handlers() {
    let flow = Project::write().flow();

    let targets = flow.targets(LENDING_FILE, line_of("await self.bus.send(ReminderSent())"));

    assert_eq!(
        targets.into_iter().collect::<Vec<_>>(),
        [place(LENDING_FILE, line_of("async def lend_again"))]
    );
}

#[test]
fn targets_on_handler_expect_publish_calls() {
    let flow = Project::write().flow();

    let targets = flow.targets(LENDING_FILE, line_of("async def remind"));

    assert_eq!(
        targets.into_iter().collect::<Vec<_>>(),
        [place(
            LENDING_FILE,
            line_of("await self.bus.send(ReminderSent())") + 4
        )]
    );
    assert!(flow.targets(LENDING_FILE, 1).is_empty());
}

#[test]
fn lenses_expect_receivers_emitters_and_undo_count() {
    let lenses = Project::write().flow().lenses(LENDING_FILE);
    let titles: Vec<(u32, &str)> = lenses
        .iter()
        .map(|lens| (lens.place.line, lens.title.as_str()))
        .collect();

    assert!(titles.contains(&(
        line_of("await self.bus.send(ReminderSent())"),
        "ReminderSent: received by 1 handler"
    )));
    assert!(titles.contains(&(line_of("async def remind"), "BookLent: emitted at 1 place")));
    assert!(titles.contains(&(
        line_of("async def remind"),
        "if this fails: 0 handlers undo earlier steps"
    )));
}

#[test]
fn findings_expect_cycle_on_each_closing_publish_call() {
    let findings = Project::write().flow().findings();
    let errors: Vec<_> = findings
        .iter()
        .filter(|finding| finding.severity == Severity::Error)
        .collect();

    let handler = line_of("class ReminderHandler");
    let closing: Vec<u32> = (1..)
        .zip(LENDING.lines())
        .filter(|(number, text)| text.contains("await self.bus.send(") && *number > handler)
        .map(|(number, _)| number)
        .collect();
    let mut lines: Vec<u32> = errors.iter().map(|finding| finding.place.line).collect();
    lines.sort();
    assert_eq!(lines, closing);
    assert!(
        errors
            .iter()
            .all(|finding| finding.message.starts_with("Event cycle: "))
    );
}

#[test]
fn focus_expect_flow_before_and_after_the_handler() {
    let flow = Project::write().flow();

    let focus = flow
        .focus(LENDING_FILE, line_of("await self.bus.send(ReminderSent())"))
        .expect("the line is inside a handler");

    assert_eq!(
        focus["node"],
        json!({
            "kind": "on_event",
            "service": "(shared)",
            "name": "ReminderHandler.remind",
            "receives": "BookLent",
            "emits": ["ReminderSent"],
            "place": {"path": LENDING_FILE, "line": line_of("async def remind")},
        })
    );
    assert_eq!(focus["after"][0][0]["name"], "ReminderHandler.lend_again");
    assert_eq!(focus["after"].as_array().map(Vec::len), Some(1));
    assert_eq!(
        focus["rollback"],
        json!([
            {"event": "BookLent", "handlers": []},
        ])
    );
    assert_eq!(
        focus["cycles"],
        json!(["ReminderSent -> BookLent -> ReminderSent"])
    );
    assert!(flow.focus("contracts.py", 3).is_none());
}

const RETURNS: &str = r#"from spakky.event.event_publisher import IAsyncEventBus
from spakky.event.stereotype.event_handler import EventHandler, on_event
from spakky.saga import on_fault

from contracts import BookReturned, HoldNotified, ShelfRestocked


@EventHandler()
class ReturnHandler:
    def __init__(self, bus: IAsyncEventBus) -> None:
        self.bus = bus

    @on_event(BookReturned)
    async def restock(self, event: BookReturned) -> None:
        await self.bus.send(ShelfRestocked())

    @on_event(ShelfRestocked)
    async def notify_hold(self, event: ShelfRestocked) -> None:
        await self.bus.send(HoldNotified())

    @on_event(HoldNotified)
    async def mail(self, event: HoldNotified) -> None: ...

    @on_fault(HoldNotified)
    async def withdraw_notice(self, fault: object) -> None: ...

    @on_fault(BookReturned)
    async def reopen_loan(self, fault: object) -> None: ...
"#;

/// Write the made-up "book return" project: the middle event has no `@on_fault` handler.
fn returns_flow(directory: &str) -> (std::path::PathBuf, spakky_cli::events::EventFlow) {
    let root = std::env::temp_dir().join(format!("{directory}-{}", std::process::id()));
    std::fs::create_dir_all(&root).expect("create the project directory");
    let contracts = CONTRACTS
        .replace("ReminderSent", "ShelfRestocked")
        .replace("BookLent", "BookReturned")
        + "\n\n@dataclass\nclass HoldNotified(AbstractIntegrationEvent): ...\n";
    std::fs::write(root.join("contracts.py"), contracts).expect("write the events");
    std::fs::write(root.join("returns.py"), RETURNS).expect("write the handlers");
    let modules = spakky_cli::source::load(&root, None).expect("load the project");
    let flow =
        spakky_cli::events::EventFlow::analyze(&spakky_cli::symbols::SymbolTable::new(&modules));
    (root, flow)
}

#[test]
fn rollback_expect_path_to_stop_at_first_event_without_fault_handler() {
    let (root, flow) = returns_flow("spakky-cli-returns-rollback");
    let line = line_in("async def mail", RETURNS);

    let focus = flow
        .focus("returns.py", line)
        .expect("the line is a handler");
    let steps: Vec<(&str, Vec<&str>)> = focus["rollback"]
        .as_array()
        .expect("rollback is a list")
        .iter()
        .map(|step| {
            let handlers = step["handlers"].as_array().expect("handlers is a list");
            (
                step["event"].as_str().expect("event is a name"),
                handlers
                    .iter()
                    .map(|handler| handler["name"].as_str().expect("handler has a name"))
                    .collect(),
            )
        })
        .collect();
    let titles: Vec<String> = flow
        .lenses("returns.py")
        .into_iter()
        .filter(|lens| lens.place.line == line)
        .map(|lens| lens.title)
        .collect();
    std::fs::remove_dir_all(&root).expect("remove the project directory");

    // HoldNotified is undone, ShelfRestocked has no @on_fault handler, so the fault of
    // BookReturned is never published even though reopen_loan would receive it.
    assert_eq!(
        steps,
        [
            ("HoldNotified", vec!["ReturnHandler.withdraw_notice"]),
            ("ShelfRestocked", vec![]),
        ]
    );
    assert!(titles.contains(&"if this fails: 1 handler undoes earlier steps".to_owned()));
}

#[test]
fn lens_on_fault_handler_expect_fault_event_name() {
    let (root, flow) = returns_flow("spakky-cli-returns-lens");
    let line = line_in("async def withdraw_notice", RETURNS);

    let titles: Vec<String> = flow
        .lenses("returns.py")
        .into_iter()
        .filter(|lens| lens.place.line == line)
        .map(|lens| lens.title)
        .collect();
    std::fs::remove_dir_all(&root).expect("remove the project directory");

    assert!(titles.contains(&"HoldNotified.fault: HoldNotified emitted at 1 place".to_owned()));
}

/// Made-up handlers: one hands on the events an aggregate recorded, one hands on the
/// items of an inbox whose property happens to be called `events` too.
const FORWARDING: &str = r#"
from spakky.domain.models.aggregate_root import AbstractAggregateRoot
from spakky.event.event_publisher import IAsyncEventPublisher
from spakky.event.stereotype.event_handler import EventHandler, on_event

from contracts import BookLent


class Loan(AbstractAggregateRoot[int]): ...


class Inbox:
    events: list[object]


@EventHandler()
class Forwarder:
    _publisher: IAsyncEventPublisher
    _inbox: Inbox

    def __init__(self, publisher: IAsyncEventPublisher, inbox: Inbox) -> None:
        self._publisher = publisher
        self._inbox = inbox

    @on_event(BookLent)
    async def recorded(self, event: BookLent) -> None:
        loan = Loan()
        for recorded in loan.events:
            await self._publisher.publish(recorded)

    @on_event(BookLent)
    async def inbox(self, event: BookLent) -> None:
        for item in self._inbox.events:
            await self._publisher.publish(item)
"#;

#[test]
fn issues_loop_over_events_expect_warning_only_when_the_object_is_not_an_aggregate() {
    let root = std::env::temp_dir().join(format!("forwarding-{}", std::process::id()));
    std::fs::create_dir_all(&root).expect("create the project directory");
    std::fs::write(root.join("contracts.py"), CONTRACTS).expect("write the events");
    std::fs::write(root.join("forwarding.py"), FORWARDING).expect("write the handlers");
    let modules = spakky_cli::source::load(&root, None).expect("load the project");
    let flow =
        spakky_cli::events::EventFlow::analyze(&spakky_cli::symbols::SymbolTable::new(&modules));
    std::fs::remove_dir_all(&root).expect("remove the project directory");

    let unresolved: Vec<String> = flow.to_json()["issues"]
        .as_array()
        .expect("issues")
        .iter()
        .filter(|issue| issue["kind"] == "unresolved_emission")
        .map(|issue| issue["subject"].to_string())
        .collect();

    let inbox_line = line_in("publish(item)", FORWARDING);
    let recorded_line = line_in("publish(recorded)", FORWARDING);
    assert_eq!(unresolved.len(), 1, "{unresolved:?}");
    assert!(
        unresolved[0].contains(&format!(":{inbox_line}")),
        "{unresolved:?}"
    );
    assert!(
        !unresolved[0].contains(&format!(":{recorded_line}")),
        "{unresolved:?}"
    );
}
