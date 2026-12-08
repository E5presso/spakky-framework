//! Projects created and checked for real: `uv` installs the framework from
//! the package index, and `ruff`, `pyrefly`, `pytest` and `spakky pods` run on
//! what was generated.
//!
//! These tests need `uv` and the network, so they are ignored by default:
//!
//! ```bash
//! cargo test --test live -- --ignored
//! ```

mod support;

use std::process::Command;

use support::{Scratch, json, stderr};

const TEMPLATES: [&str; 4] = ["web", "cli", "worker", "minimal"];
/// Packages that give a project everything the generate kinds import.
const PACKAGES_FOR_EVERY_KIND: [&str; 6] = ["domain", "data", "event", "task", "grpc", "typer"];
const KINDS: [(&str, &str); 19] = [
    ("entity", "Customer"),
    ("aggregate", "Order"),
    ("aggregate", "InternationalShipmentConsignment"),
    ("value-object", "money"),
    ("domain-event", "OrderPlaced"),
    ("integration-event", "order-shipped"),
    ("usecase", "PlaceOrder"),
    ("command", "CancelOrder"),
    ("query", "FindOrders"),
    ("repository", "Order"),
    ("repository", "InternationalShipmentConsignment"),
    ("controller", "Order"),
    ("grpc-controller", "Account"),
    ("cli-controller", "Order"),
    ("event-handler", "OrderPlaced"),
    ("task-handler", "Report"),
    ("aspect", "Audited"),
    ("pod", "PriceCalculator"),
    ("configuration", "Payment"),
];

/// Run `uv run <arguments>` in `project` and fail the test when it fails.
fn uv_run(scratch: &Scratch, project: &str, arguments: &[&str]) {
    let output = Command::new("uv")
        .arg("run")
        .args(arguments)
        .current_dir(scratch.path(project))
        .output()
        .expect("run uv");
    assert!(
        output.status.success(),
        "`uv run {}` failed in {project}:\n{}{}",
        arguments.join(" "),
        String::from_utf8_lossy(&output.stdout),
        String::from_utf8_lossy(&output.stderr)
    );
}

/// The checks a generated project must pass untouched.
fn check(scratch: &Scratch, project: &str) {
    uv_run(scratch, project, &["ruff", "check", "."]);
    uv_run(scratch, project, &["ruff", "format", "--check", "."]);
    uv_run(scratch, project, &["pyrefly", "check"]);
    uv_run(
        scratch,
        project,
        &["pytest", "-q", "-p", "no:cacheprovider"],
    );
    let pods = scratch.spakky(&["pods", project]);
    assert_eq!(
        json(&pods)["findings"].as_array().map(Vec::len),
        Some(0),
        "{project}"
    );
}

#[test]
#[ignore = "needs uv and the network"]
fn init_every_template_expect_checks_pass_untouched() {
    for template in TEMPLATES {
        let scratch = Scratch::new("live-init");

        let output = scratch.spakky(&["init", "app", "--template", template]);

        assert!(output.status.success(), "{template}: {}", stderr(&output));
        check(&scratch, "app");
    }
}

#[test]
#[ignore = "needs uv and the network"]
fn init_with_several_plugins_expect_checks_pass_untouched() {
    let combinations: [(&str, &[&str]); 4] = [
        (
            "web",
            &["sqlalchemy", "logging", "mediator", "opentelemetry"],
        ),
        ("web", &["rabbitmq", "redis", "oidc", "policy", "grpc"]),
        ("worker", &["kafka", "logging", "sqlalchemy"]),
        ("cli", &["llm", "mcp", "logging", "cryptography"]),
    ];
    for (template, plugins) in combinations {
        let scratch = Scratch::new("live-plugins");
        let mut arguments = vec![
            "init",
            "a-long-project-name-that-wraps-lines",
            "--template",
            template,
        ];
        for plugin in plugins {
            arguments.extend(["--plugin", plugin]);
        }

        let output = scratch.spakky(&arguments);

        assert!(
            output.status.success(),
            "{template} {plugins:?}: {}",
            stderr(&output)
        );
        check(&scratch, "a-long-project-name-that-wraps-lines");
    }
}

#[test]
#[ignore = "needs uv and the network"]
fn generate_every_kind_expect_checks_pass_untouched() {
    let scratch = Scratch::new("live-generate");
    let created = scratch.spakky(&["init", "shop", "--template", "web"]);
    assert!(created.status.success(), "{}", stderr(&created));
    let mut arguments = vec!["add", "--project", "shop"];
    arguments.extend(PACKAGES_FOR_EVERY_KIND);
    let added = scratch.spakky(&arguments);
    assert!(added.status.success(), "{}", stderr(&added));

    for (kind, name) in KINDS {
        let output = scratch.spakky(&["generate", kind, name, "--project", "shop", "--json"]);

        assert!(output.status.success(), "{kind}: {}", stderr(&output));
        assert_eq!(json(&output)["formatted"], true, "{kind}");
    }

    check(&scratch, "shop");
}

#[test]
#[ignore = "needs uv and the network"]
fn generate_plugin_expect_checks_pass_untouched() {
    let scratch = Scratch::new("live-plugin");

    let output = scratch.spakky(&["generate", "plugin", "acme"]);

    assert!(output.status.success(), "{}", stderr(&output));
    uv_run(&scratch, "spakky-acme", &["ruff", "check", "."]);
    uv_run(&scratch, "spakky-acme", &["ruff", "format", "--check", "."]);
    uv_run(&scratch, "spakky-acme", &["pyrefly", "check"]);
    uv_run(
        &scratch,
        "spakky-acme",
        &["pytest", "-q", "-p", "no:cacheprovider"],
    );
}

#[test]
#[ignore = "needs uv and the network"]
fn add_and_remove_with_uv_expect_dependency_with_version_and_then_gone() {
    let scratch = Scratch::new("live-add");
    let created = scratch.spakky(&["init", "app", "--template", "minimal"]);
    assert!(created.status.success(), "{}", stderr(&created));

    let added = scratch.spakky(&["add", "logging", "--project", "app"]);
    let with_plugin = scratch.read("app/pyproject.toml");
    let removed = scratch.spakky(&["remove", "logging", "--project", "app"]);

    assert!(added.status.success(), "{}", stderr(&added));
    assert!(with_plugin.contains("\"spakky-logging>="), "{with_plugin}");
    assert!(removed.status.success(), "{}", stderr(&removed));
    assert!(
        !scratch
            .read("app/pyproject.toml")
            .contains("spakky-logging")
    );
    check(&scratch, "app");
}

/// Run `uv tool run ruff <arguments>` in `project` and fail the test when it fails.
fn ruff(scratch: &Scratch, project: &str, arguments: &[&str]) {
    let output = Command::new("uv")
        .args(["tool", "run", "ruff"])
        .args(arguments)
        .current_dir(scratch.path(project))
        .output()
        .expect("run uv");
    assert!(
        output.status.success(),
        "`ruff {}` failed in {project}:\n{}{}",
        arguments.join(" "),
        String::from_utf8_lossy(&output.stdout),
        String::from_utf8_lossy(&output.stderr)
    );
}

/// Without `uv`, nothing formats the files after they are written: the
/// templates alone have to match `ruff format`, whatever the package name is.
#[test]
#[ignore = "needs uv and the network"]
fn init_and_generate_without_uv_expect_ruff_passes_for_short_and_long_packages() {
    let packages = ["shop", "an_application_with_a_very_long_package_name_x"];
    for template in TEMPLATES {
        for package in packages {
            let scratch = Scratch::new("live-unformatted");
            let mut arguments = vec![
                "init",
                "app",
                "--template",
                template,
                "--package",
                package,
                "--no-sync",
            ];
            for plugin in [
                "fastapi",
                "grpc",
                "typer",
                "celery",
                "mediator",
                "sqlalchemy",
                "logging",
            ] {
                arguments.extend(["--plugin", plugin]);
            }
            let created = scratch.spakky(&arguments);
            assert!(created.status.success(), "{template}: {}", stderr(&created));
            for (kind, name) in KINDS {
                // `configuration` needs pydantic-settings, which only `uv` adds.
                if kind == "configuration" {
                    continue;
                }
                let output =
                    scratch.spakky(&["generate", kind, name, "--project", "app", "--no-format"]);
                assert!(output.status.success(), "{kind}: {}", stderr(&output));
            }

            ruff(&scratch, "app", &["format", "--check", "."]);
            ruff(&scratch, "app", &["check", "."]);
        }
    }
}
