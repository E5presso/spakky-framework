//! `spakky check`: the findings of the analyses as lines for a terminal and for CI.

mod common;
mod support;

use common::{LENDING_FILE, Project, line_of};
use serde_json::{Value, json};
use support::{Scratch, json as stdout_json, stderr, stdout};

const FAILURE_EXIT_CODE: i32 = 1;
const WARNING: &str = include_str!("checks/warning.py");
const CLEAN: &str = include_str!("checks/clean.py");

fn check(project: &Project, arguments: &[&str]) -> std::process::Output {
    let mut command = std::process::Command::new(env!("CARGO_BIN_EXE_spakky"));
    command
        .arg("check")
        .args(arguments)
        .current_dir(&project.root);
    command.output().expect("run spakky")
}

#[test]
fn check_with_errors_expect_one_line_per_finding_a_summary_and_exit_code_1() {
    let project = Project::write();

    let output = check(&project, &[]);

    let text = stdout(&output);
    assert_eq!(output.status.code(), Some(FAILURE_EXIT_CODE));
    assert!(
        text.contains(&format!(
            "{LENDING_FILE}:{}:9: error: 2 pods provide INotifier (EmailNotifier, SmsNotifier). \
             Mark one with @Primary, or select one with a Qualifier.\n",
            line_of("notifier: INotifier")
        )),
        "{text}"
    );
    assert!(
        text.contains(&format!(
            "{LENDING_FILE}:{}:9: warning: No pod in this workspace provides IClock.\n",
            line_of("clock: IClock")
        )),
        "{text}"
    );
    assert_eq!(
        text.lines().last(),
        Some("Checked 5 files: 9 errors, 1 warning, 2 information")
    );
    assert_eq!(text.lines().count(), 13);
}

#[test]
fn check_with_a_root_argument_expect_paths_that_start_at_the_root() {
    let project = Project::write();
    let parent = project.root.parent().expect("a parent");
    let name = project
        .root
        .file_name()
        .expect("a name")
        .to_string_lossy()
        .into_owned();

    let output = std::process::Command::new(env!("CARGO_BIN_EXE_spakky"))
        .args(["check", &name])
        .current_dir(parent)
        .output()
        .expect("run spakky");

    assert!(
        stdout(&output)
            .lines()
            .next()
            .is_some_and(|line| line.starts_with(&format!("{name}/fines.py:"))),
        "{}",
        stdout(&output)
    );
}

#[test]
fn check_as_json_expect_diagnostics_and_summary_and_nothing_else_on_stdout() {
    let project = Project::write();

    let output = check(&project, &["--json"]);

    let report = stdout_json(&output);
    assert_eq!(output.status.code(), Some(FAILURE_EXIT_CODE));
    assert_eq!(
        report["summary"],
        json!({"files": 5, "errors": 9, "warnings": 1, "information": 2})
    );
    assert_eq!(report["root"], ".");
    let ambiguous = report["diagnostics"]
        .as_array()
        .expect("diagnostics")
        .iter()
        .find(|diagnostic| {
            diagnostic["message"]
                .as_str()
                .is_some_and(|m| m.contains("INotifier"))
        })
        .expect("the ambiguous injection");
    assert_eq!(ambiguous["path"], LENDING_FILE);
    assert_eq!(ambiguous["line"], line_of("notifier: INotifier"));
    assert_eq!(ambiguous["column"], 9);
    assert_eq!(ambiguous["severity"], "error");
    assert_eq!(ambiguous["source"], "pods");
    assert_eq!(ambiguous["code"], "ambiguous-injection");
    assert_eq!(
        ambiguous["arguments"],
        json!({"type": "INotifier", "candidates": ["EmailNotifier", "SmsNotifier"]})
    );
    assert_eq!(
        ambiguous["related"],
        json!([
            {"path": LENDING_FILE, "line": line_of("class EmailNotifier"), "message": "Candidate: EmailNotifier"},
            {"path": LENDING_FILE, "line": line_of("class SmsNotifier"), "message": "Candidate: SmsNotifier"},
        ])
    );
}

/// An editor words a finding itself from `code` and `arguments`, so every finding has a known code.
#[test]
fn check_as_json_expect_every_diagnostic_to_name_its_rule_and_arguments() {
    let project = Project::write();

    let report = stdout_json(&check(&project, &["--json"]));

    let diagnostics = report["diagnostics"].as_array().expect("diagnostics");
    let codes: Vec<&str> = diagnostics
        .iter()
        .map(|diagnostic| diagnostic["code"].as_str().expect("code"))
        .collect();
    assert!(
        codes
            .iter()
            .all(|code| spakky_cli::places::RULES.contains(code))
    );
    assert!(diagnostics.iter().all(|d| d["arguments"].is_object()));
    let missing = diagnostics
        .iter()
        .find(|diagnostic| diagnostic["code"] == "missing-pod")
        .expect("a missing pod");
    assert!(missing["arguments"]["type"].is_string());
}

/// `check` prints what `pods` lists and the language server marks: one analysis, three outlets.
#[test]
fn check_expect_the_findings_of_the_pods_command_and_of_the_event_flow() {
    let project = Project::write();

    let checked = stdout_json(&check(&project, &["--json"]));
    let pods = stdout_json(
        &std::process::Command::new(env!("CARGO_BIN_EXE_spakky"))
            .args(["pods", "."])
            .current_dir(&project.root)
            .output()
            .expect("run spakky"),
    );

    let key = |path: &Value, line: &Value, severity: &Value, message: &Value| {
        format!("{path}:{line}:{severity}:{message}")
    };
    let of_source = |source: &str| -> Vec<String> {
        let mut found: Vec<String> = checked["diagnostics"]
            .as_array()
            .expect("diagnostics")
            .iter()
            .filter(|d| d["source"] == source)
            .map(|d| key(&d["path"], &d["line"], &d["severity"], &d["message"]))
            .collect();
        found.sort();
        found
    };
    let mut from_pods: Vec<String> = pods["findings"]
        .as_array()
        .expect("findings")
        .iter()
        .map(|f| {
            key(
                &f["place"]["path"],
                &f["place"]["line"],
                &f["severity"],
                &f["message"],
            )
        })
        .collect();
    from_pods.sort();
    let mut from_flow: Vec<String> = project
        .flow()
        .findings()
        .iter()
        .map(|f| {
            key(
                &json!(f.place.path),
                &json!(f.place.line),
                &json!(f.severity.name()),
                &json!(f.message),
            )
        })
        .collect();
    from_flow.sort();
    assert_eq!(of_source("pods"), from_pods);
    assert_eq!(of_source("events"), from_flow);
    assert!(!from_pods.is_empty() && !from_flow.is_empty());
}

#[test]
fn check_with_only_a_warning_expect_success_unless_strict() {
    let scratch = Scratch::new("check-warning");
    scratch.write("app/scheduler.py", WARNING);

    let lenient = scratch.spakky(&["check", "app"]);
    let strict = scratch.spakky(&["check", "app", "--strict"]);
    let strict_json = scratch.spakky(&["check", "app", "--strict", "--json"]);

    assert!(lenient.status.success(), "{}", stdout(&lenient));
    assert_eq!(
        stdout(&lenient),
        "app/scheduler.py:11:24: warning: No pod in this workspace provides IClock.\n\
         Checked 1 file: 0 errors, 1 warning, 0 information\n"
    );
    assert_eq!(strict.status.code(), Some(FAILURE_EXIT_CODE));
    assert_eq!(stdout(&strict), stdout(&lenient));
    assert_eq!(strict_json.status.code(), Some(FAILURE_EXIT_CODE));
    assert_eq!(stdout_json(&strict_json)["summary"]["warnings"], 1);
}

#[test]
fn check_without_findings_expect_summary_only_and_success_even_when_strict() {
    let scratch = Scratch::new("check-clean");
    scratch.write("scheduler.py", CLEAN);

    let output = scratch.spakky(&["check", "--strict"]);

    assert!(output.status.success());
    assert_eq!(
        stdout(&output),
        "Checked 1 file: 0 errors, 0 warnings, 0 information\n"
    );
}

#[test]
fn check_of_a_file_that_does_not_parse_expect_failure_naming_the_file() {
    let scratch = Scratch::new("check-syntax");
    scratch.write("app/broken.py", "def (:\n");

    let output = scratch.spakky(&["check", "app"]);
    let as_json = scratch.spakky(&["check", "app", "--json"]);

    assert_eq!(output.status.code(), Some(FAILURE_EXIT_CODE));
    assert!(stdout(&output).is_empty());
    assert!(
        stderr(&output).contains("error: broken.py:"),
        "{}",
        stderr(&output)
    );
    assert_eq!(stdout_json(&as_json)["error"]["kind"], "failure");
}

#[test]
fn pods_and_events_after_check_was_added_expect_no_column_in_their_output() {
    let project = Project::write();

    let pods = stdout_json(
        &std::process::Command::new(env!("CARGO_BIN_EXE_spakky"))
            .args(["pods", "."])
            .current_dir(&project.root)
            .output()
            .expect("run spakky"),
    );

    let finding = &pods["findings"][0];
    let mut keys: Vec<&str> = finding
        .as_object()
        .expect("a finding")
        .keys()
        .map(String::as_str)
        .collect();
    keys.sort_unstable();
    assert_eq!(keys, ["message", "place", "severity"]);
}
