//! What an editor shows about the event flow at a file and line.

mod common;

use common::{LENDING, LENDING_FILE, Project, line_of, place};
use serde_json::json;
use spakky_analyzer::places::Severity;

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
            {"event": "ReminderSent", "handlers": []},
        ])
    );
    assert_eq!(
        focus["cycles"],
        json!(["ReminderSent -> BookLent -> ReminderSent"])
    );
    assert!(flow.focus("contracts.py", 3).is_none());
}
