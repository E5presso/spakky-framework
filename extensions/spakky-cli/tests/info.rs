//! `spakky info`: the tools and the framework packages of a project.

mod support;

use serde_json::{Value, json};
use support::{Scratch, json as stdout_json, stderr, stdout};

const MANIFEST: &str = r#"[project]
name = "shop"
version = "1.2.3"
requires-python = ">=3.12"
dependencies = [
    "spakky>=16.0.0",
    "spakky-fastapi[standard]>=16.0.0; python_version >= '3.12'",
    "spakky-sqlalchemy",
    "pydantic>=2",
]

[dependency-groups]
dev = ["pytest>=8", "spakky-cli>=0.4.0"]

[tool.spakky]
package = "shop"

[tool.spakky.run]
kind = "asgi"
target = "shop.main:api"
"#;

const LOCK: &str = r#"version = 1

[[package]]
name = "fastapi"
version = "0.135.3"

[[package]]
name = "shop"
version = "1.2.3"
source = { editable = "." }

[[package]]
name = "spakky"
version = "16.0.1"

[[package]]
name = "spakky-actuator"
version = "16.0.0"

[[package]]
name = "spakky-cli"
version = "0.4.0"

[[package]]
name = "spakky-fastapi"
version = "16.0.2"

[[package]]
name = "spakky-future"
version = "1.0.0"

[[package]]
name = "spakky-sqlalchemy"
version = "16.0.0"
"#;

fn packages(report: &Value) -> Vec<String> {
    report["project"]["packages"]
        .as_array()
        .expect("packages")
        .iter()
        .map(|package| {
            format!(
                "{} {} {} {}",
                package["name"].as_str().expect("name"),
                package["version"].as_str().unwrap_or("-"),
                package["requirement"].as_str().unwrap_or("-"),
                package["role"].as_str().expect("role"),
            )
        })
        .collect()
}

#[test]
fn info_of_a_locked_project_expect_versions_from_the_lock_and_roles_from_the_catalog() {
    let scratch = Scratch::new("info-locked");
    scratch.write("pyproject.toml", MANIFEST);
    scratch.write("uv.lock", LOCK);
    scratch.write(".python-version", "3.13\n");

    let output = scratch.spakky(&["info", "--json"]);

    let report = stdout_json(&output);
    assert!(output.status.success(), "{}", stderr(&output));
    assert_eq!(report["cli"]["version"], env!("CARGO_PKG_VERSION"));
    let project = &report["project"];
    assert_eq!(project["name"], "shop");
    assert_eq!(project["version"], "1.2.3");
    assert_eq!(project["directory"], scratch.root.display().to_string());
    assert_eq!(project["package"], "shop");
    assert_eq!(
        project["run"],
        json!({"kind": "asgi", "target": "shop.main:api"})
    );
    assert_eq!(
        project["python"],
        json!({"pinned": "3.13", "requires": ">=3.12"})
    );
    assert_eq!(project["packages_from"], "uv.lock");
    assert_eq!(
        packages(&report),
        [
            "spakky 16.0.1 >=16.0.0 framework",
            "spakky-actuator 16.0.0 - core",
            "spakky-cli 0.4.0 >=0.4.0 tool",
            "spakky-fastapi 16.0.2 >=16.0.0 plugin",
            "spakky-future 1.0.0 - other",
            "spakky-sqlalchemy 16.0.0  plugin",
        ]
    );
    assert_eq!(project["plugins"], json!(["fastapi", "sqlalchemy"]));
    let fastapi = &project["packages"][3];
    assert_eq!(fastapi["short_name"], "fastapi");
    assert_eq!(fastapi["category"], "web");
}

#[test]
fn info_of_a_project_without_lock_expect_requirements_of_pyproject() {
    let scratch = Scratch::new("info-unlocked");
    scratch.write("pyproject.toml", MANIFEST);

    let report = stdout_json(&scratch.spakky(&["info", "--json"]));

    assert_eq!(report["project"]["packages_from"], "pyproject.toml");
    assert_eq!(
        packages(&report),
        [
            "spakky - >=16.0.0 framework",
            "spakky-cli - >=0.4.0 tool",
            "spakky-fastapi - >=16.0.0 plugin",
            "spakky-sqlalchemy -  plugin",
        ]
    );
    assert_eq!(
        report["project"]["python"],
        json!({"pinned": null, "requires": ">=3.12"})
    );
}

#[test]
fn info_outside_a_project_expect_tools_only() {
    let scratch = Scratch::new("info-nowhere");

    let as_json = scratch.spakky(&["info", "--json"]);
    let as_text = scratch.spakky(&["info"]);

    assert!(as_json.status.success());
    assert_eq!(stdout_json(&as_json)["project"], Value::Null);
    assert!(
        stdout(&as_text).starts_with(&format!("spakky {}\nuv", env!("CARGO_PKG_VERSION"))),
        "{}",
        stdout(&as_text)
    );
    assert_eq!(stdout(&as_text).lines().count(), 2);
}

#[test]
fn info_with_project_option_expect_that_project() {
    let scratch = Scratch::new("info-project");
    scratch.write("services/shop/pyproject.toml", MANIFEST);

    let report = stdout_json(&scratch.spakky(&["info", "--project", "services/shop", "--json"]));

    assert_eq!(report["project"]["name"], "shop");
}

#[test]
fn info_of_a_minimal_pyproject_expect_missing_values_as_null() {
    let scratch = Scratch::new("info-minimal");
    scratch.write("pyproject.toml", "[project]\nname = \"tool\"\n");

    let output = scratch.spakky(&["info", "--json"]);
    let as_text = scratch.spakky(&["info"]);

    let project = &stdout_json(&output)["project"];
    assert_eq!(project["package"], Value::Null);
    assert_eq!(project["run"], json!({"kind": null, "target": null}));
    assert_eq!(project["packages"], json!([]));
    assert!(stdout(&as_text).contains("  run        - -\n"));
}

#[test]
fn info_as_text_expect_project_and_package_lines() {
    let scratch = Scratch::new("info-text");
    scratch.write("pyproject.toml", MANIFEST);
    scratch.write("uv.lock", LOCK);

    let text = stdout(&scratch.spakky(&["info"]));

    assert!(text.contains("\nProject shop 1.2.3\n"), "{text}");
    assert!(text.contains("  run        asgi shop.main:api\n"), "{text}");
    assert!(text.contains("\nPackages (uv.lock)\n"), "{text}");
    assert!(
        text.lines().any(|line| {
            line.split_whitespace().collect::<Vec<_>>()
                == ["spakky-fastapi", "16.0.2", "plugin", "(web)"]
        }),
        "{text}"
    );
}

#[cfg(unix)]
#[test]
fn info_expect_version_of_the_uv_that_would_be_started() {
    let scratch = Scratch::new("info-uv");
    let uv = scratch.script("uv", "echo 'uv 9.8.7 (test build)'\n");
    let missing = scratch.path("no-such-uv");

    let found = stdout_json(&scratch.spakky_with(&["info", "--json"], &[("SPAKKY_UV", &uv)]));
    let absent = scratch.spakky_with(&["info", "--json"], &[("SPAKKY_UV", &missing)]);
    let absent_text = scratch.spakky_with(&["info"], &[("SPAKKY_UV", &missing)]);

    assert_eq!(
        found["uv"],
        json!({"program": uv.display().to_string(), "version": "9.8.7 (test build)"})
    );
    assert!(absent.status.success());
    assert_eq!(stdout_json(&absent)["uv"]["version"], Value::Null);
    assert!(stdout(&absent_text).contains("was not found"));
}

#[test]
fn info_of_a_pyproject_that_does_not_parse_expect_failure() {
    let scratch = Scratch::new("info-broken");
    scratch.write("pyproject.toml", "[project\n");

    let output = scratch.spakky(&["info", "--json"]);

    assert_eq!(output.status.code(), Some(1));
    assert_eq!(stdout_json(&output)["error"]["kind"], "failure");
}
