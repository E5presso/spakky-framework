//! The command line itself: help, version, exit codes, and the analysis commands as before.

mod common;
mod support;

use common::Project;
use serde_json::json;
use spakky_cli::projects::Projects;
use spakky_cli::source::load;
use spakky_cli::symbols::SymbolTable;
use support::{Scratch, json as stdout_json, stderr, stdout};

const USAGE_EXIT_CODE: i32 = 2;

#[test]
fn version_expect_package_version() {
    let scratch = Scratch::new("version");

    let output = scratch.spakky(&["--version"]);

    assert!(output.status.success());
    assert_eq!(
        stdout(&output),
        format!("spakky {}\n", env!("CARGO_PKG_VERSION"))
    );
}

#[test]
fn help_expect_every_command_listed() {
    let scratch = Scratch::new("help");

    let output = scratch.spakky(&["--help"]);

    assert!(output.status.success());
    for command in [
        "serve", "pods", "events", "catalog", "init", "add", "remove", "generate", "run", "test",
        "check", "info", "routes", "image",
    ] {
        assert!(
            stdout(&output).contains(&format!("\n  {command}")),
            "{command} is not listed"
        );
    }
    for command in [
        "pods", "events", "catalog", "init", "add", "remove", "generate", "g", "run", "test",
        "check", "info", "routes", "image",
    ] {
        assert!(
            scratch.spakky(&[command, "--help"]).status.success(),
            "{command} --help failed"
        );
    }
}

#[test]
fn wrong_arguments_expect_usage_on_stderr_and_exit_code_2() {
    let scratch = Scratch::new("usage");

    for arguments in [
        &[][..],
        &["pods"],
        &["unknown", "."],
        &["pods", ".", "extra"],
    ] {
        let output = scratch.spakky(arguments);

        assert_eq!(output.status.code(), Some(USAGE_EXIT_CODE), "{arguments:?}");
        assert!(stdout(&output).is_empty(), "{arguments:?}");
        assert!(stderr(&output).contains("Usage: spakky"), "{arguments:?}");
    }
}

/// `spakky pods <root>` prints what it printed before the command line was rewritten.
#[test]
fn pods_expect_pod_tree_and_findings_as_indented_json() {
    let project = Project::write();
    let scratch = Scratch::new("pods");
    let modules = load(&project.root, None).expect("load the project");
    let graph = spakky_cli::pods::PodGraph::analyze_within(
        &SymbolTable::new(&modules),
        &Projects::read(&project.root),
    );
    let findings: Vec<serde_json::Value> = graph
        .findings()
        .iter()
        .map(|finding| {
            json!({
                "place": finding.place,
                "severity": finding.severity.name(),
                "message": finding.message,
            })
        })
        .collect();
    let expected = json!({"pods": graph.tree(), "findings": findings});
    let root = project.root.to_string_lossy();

    let output = scratch.spakky(&["pods", &root]);
    let timed = scratch.spakky(&["pods", &root, "--timings"]);

    assert!(output.status.success());
    assert_eq!(stdout(&output), format!("{expected:#}\n"));
    assert!(stderr(&output).is_empty());
    assert_eq!(stdout(&timed), stdout(&output));
    assert!(stderr(&timed).starts_with("files "));
}

/// 0.3.0 took `--timings` anywhere on the command line, any number of times.
#[test]
fn timings_before_and_after_the_command_expect_same_output_and_times_on_stderr() {
    let project = Project::write();
    let scratch = Scratch::new("timings");
    let root = project.root.to_string_lossy();
    let root: &str = &root;

    for command in ["pods", "events"] {
        let plain = scratch.spakky(&[command, root]);
        assert!(plain.status.success());
        assert!(stderr(&plain).is_empty());
        let placements: [&[&str]; 4] = [
            &["--timings", command, root],
            &[command, "--timings", root],
            &[command, root, "--timings"],
            &["--timings", command, root, "--timings"],
        ];
        for arguments in placements {
            let timed = scratch.spakky(arguments);

            assert!(timed.status.success(), "{arguments:?}: {}", stderr(&timed));
            assert_eq!(stdout(&timed), stdout(&plain), "{arguments:?}");
            assert!(stderr(&timed).starts_with("files "), "{arguments:?}");
        }
    }
}

#[test]
fn timings_with_a_command_that_measures_nothing_expect_accepted_and_ignored() {
    let scratch = Scratch::new("timings-ignored");

    let before = scratch.spakky(&["--timings", "catalog"]);
    let after = scratch.spakky(&["catalog", "--timings"]);
    let plain = scratch.spakky(&["catalog"]);

    assert!(before.status.success(), "{}", stderr(&before));
    assert!(after.status.success(), "{}", stderr(&after));
    assert_eq!(stdout(&before), stdout(&plain));
    assert_eq!(stdout(&after), stdout(&plain));
    assert!(stderr(&before).is_empty());
}

#[test]
fn events_expect_event_flow_as_indented_json() {
    let project = Project::write();
    let scratch = Scratch::new("events");
    let expected = project.flow().to_json();
    let root = project.root.to_string_lossy();

    let output = scratch.spakky(&["events", &root]);

    assert!(output.status.success());
    assert_eq!(stdout(&output), format!("{expected:#}\n"));
}

#[test]
fn analysis_of_missing_root_expect_exit_code_1() {
    let scratch = Scratch::new("missing");

    let output = scratch.spakky(&["pods", "does-not-exist"]);

    assert_eq!(output.status.code(), Some(1));
    assert!(stdout(&output).is_empty());
}

#[test]
fn catalog_as_json_expect_templates_plugins_core_and_kinds() {
    let scratch = Scratch::new("catalog");

    let output = scratch.spakky(&["catalog", "--json"]);
    let catalog = stdout_json(&output);

    assert!(output.status.success());
    let names = |key: &str| -> Vec<String> {
        catalog[key]
            .as_array()
            .expect("an array")
            .iter()
            .map(|item| item["name"].as_str().expect("a name").to_owned())
            .collect()
    };
    assert_eq!(
        names("templates"),
        ["web", "cli", "worker", "event", "minimal"]
    );
    assert!(names("plugins").contains(&"fastapi".to_owned()));
    assert!(names("core").contains(&"domain".to_owned()));
    assert!(names("generate").contains(&"usecase".to_owned()));
    let fastapi = &catalog["plugins"][0];
    assert_eq!(fastapi["package"], "spakky-fastapi");
    assert_eq!(fastapi["category"], "web");
    assert_eq!(fastapi["publisher"], "official");
    assert_eq!(fastapi["source"], "builtin");
    assert_eq!(
        fastapi["description"],
        serde_json::json!({
            "en": "REST API with FastAPI and @ApiController",
            "ko": "FastAPI와 @ApiController로 만드는 REST API",
        })
    );
    assert_eq!(fastapi["env"][0]["name"], "SPAKKY_FASTAPI_TITLE");
    assert_eq!(catalog["list"], serde_json::json!({"source": "builtin"}));
    assert_eq!(catalog["categories"][0]["title"]["ko"], "웹");
    assert_eq!(catalog["templates"][0]["run"]["kind"], "asgi");
}

#[test]
fn catalog_as_text_expect_every_section() {
    let scratch = Scratch::new("catalog-text");

    let output = scratch.spakky(&["catalog"]);

    for heading in ["Templates", "Plugins", "Core packages", "Kinds"] {
        assert!(stdout(&output).contains(heading), "{heading} is missing");
    }
}
