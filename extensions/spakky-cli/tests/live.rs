//! Projects created and checked for real: `uv` installs the framework from
//! the package index, and `ruff`, `pyrefly`, `pytest` and `spakky pods` run on
//! what was generated.
//!
//! These tests need `uv` and the network, so they are ignored by default:
//!
//! ```bash
//! cargo test --test live -- --ignored
//! ```
//!
//! A new project requires `spakky-cli` of at least this version. Before that
//! version is on the package index, build the wheel and let `uv` find it:
//!
//! ```bash
//! uv build --wheel --out-dir /tmp/spakky-wheels .
//! UV_FIND_LINKS=/tmp/spakky-wheels cargo test --test live -- --ignored
//! ```
//!
//! The image test also needs a running Docker; without one it only checks the
//! files `spakky image --no-build` writes.

mod support;

use std::io::{Read, Write};
use std::net::{TcpListener, TcpStream};
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant};

use support::{Scratch, json, stderr, stdout};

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

/// How long a server is given to answer its first request; far more than it needs.
const SERVER_TIMEOUT: Duration = Duration::from_secs(120);
const RETRY: Duration = Duration::from_millis(200);
const OK_STATUS: &str = "HTTP/1.1 200";

/// A port nothing listens on right now.
fn free_port() -> u16 {
    TcpListener::bind(("127.0.0.1", 0))
        .expect("bind a port")
        .local_addr()
        .expect("the bound address")
        .port()
}

/// The answer to `GET <path>` on the port, or None while nothing answers.
fn get(port: u16, path: &str) -> Option<String> {
    let mut stream = TcpStream::connect(("127.0.0.1", port)).ok()?;
    stream
        .write_all(
            format!("GET {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
                .as_bytes(),
        )
        .ok()?;
    let mut answer = String::new();
    stream.read_to_string(&mut answer).ok()?;
    (!answer.is_empty()).then_some(answer)
}

/// The answer to `GET <path>` once the server on the port is up.
fn get_when_up(port: u16, path: &str, server: &mut Child) -> String {
    let deadline = Instant::now() + SERVER_TIMEOUT;
    loop {
        if let Some(answer) = get(port, path) {
            return answer;
        }
        if let Some(status) = server.try_wait().expect("ask for the server") {
            panic!("the server ended before it answered ({status})");
        }
        assert!(Instant::now() < deadline, "nothing answered on port {port}");
        std::thread::sleep(RETRY);
    }
}

fn web_project(label: &str) -> Scratch {
    let scratch = Scratch::new(label);
    let created = scratch.spakky(&["init", "app", "--template", "web"]);
    assert!(created.status.success(), "{}", stderr(&created));
    scratch
}

#[cfg(unix)]
#[test]
#[ignore = "needs uv and the network"]
fn run_of_a_web_project_expect_server_that_answers_and_stops_when_told() {
    let scratch = web_project("live-run");
    let port = free_port();

    let mut server = Command::new(env!("CARGO_BIN_EXE_spakky"))
        .args(["run", "--project", "app", "--port", &port.to_string()])
        .current_dir(&scratch.root)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .expect("start spakky run");
    let greeting = get_when_up(port, "/greetings/Spakky", &mut server);
    let health = get(port, "/actuator/health").expect("an answer");
    let stopped = Command::new("kill")
        .args(["-TERM", &server.id().to_string()])
        .status()
        .expect("run kill");
    let ended = server.wait().expect("wait for spakky run");

    assert!(greeting.starts_with(OK_STATUS), "{greeting}");
    assert!(greeting.contains("Spakky"), "{greeting}");
    assert!(health.starts_with(OK_STATUS), "{health}");
    assert!(stopped.success());
    // uvicorn shuts down and exits by itself: no signal ended `spakky`.
    assert!(ended.code().is_some(), "{ended}");
    assert!(get(port, "/greetings/Spakky").is_none());
}

#[test]
#[ignore = "needs uv and the network"]
fn test_check_routes_and_info_of_a_web_project_expect_them_to_agree_with_the_project() {
    let scratch = web_project("live-commands");

    let tested = scratch.spakky(&[
        "test",
        "--project",
        "app",
        "--",
        "-q",
        "-p",
        "no:cacheprovider",
    ]);
    let failing = scratch.spakky(&["test", "--project", "app", "--", "-k", "no_such_test"]);
    let checked = scratch.spakky(&["check", "app", "--strict"]);
    let routes = json(&scratch.spakky(&["routes", "app", "--json"]));
    let info = json(&scratch.spakky(&["info", "--project", "app", "--json"]));

    assert!(
        tested.status.success(),
        "{}{}",
        stdout(&tested),
        stderr(&tested)
    );
    // pytest ends with 5 when it collects no test.
    assert_eq!(failing.status.code(), Some(5));
    assert!(checked.status.success(), "{}", stdout(&checked));
    let listed: Vec<String> = routes["routes"]
        .as_array()
        .expect("routes")
        .iter()
        .map(|route| {
            format!(
                "{} {} {}",
                route["method"].as_str().unwrap_or("-"),
                route["path"].as_str().unwrap_or("-"),
                route["provided_by"].as_str().unwrap_or("-"),
            )
        })
        .collect();
    assert_eq!(
        listed,
        [
            "GET /greetings/{name} -",
            "GET /actuator/health spakky-fastapi",
            "GET /actuator/readiness spakky-fastapi",
            "GET /actuator/liveness spakky-fastapi",
            "GET /actuator/info spakky-fastapi",
        ]
    );
    let lock: toml::Table = scratch
        .read("app/uv.lock")
        .parse()
        .expect("uv.lock is TOML");
    let locked: Vec<(&str, &str)> = lock["package"]
        .as_array()
        .expect("packages")
        .iter()
        .filter_map(|package| {
            Some((
                package.get("name")?.as_str()?,
                package.get("version")?.as_str()?,
            ))
        })
        .filter(|(name, _)| *name == "spakky" || name.starts_with("spakky-"))
        .collect();
    let reported: Vec<(&str, &str)> = info["project"]["packages"]
        .as_array()
        .expect("packages")
        .iter()
        .map(|package| {
            (
                package["name"].as_str().expect("name"),
                package["version"].as_str().expect("version"),
            )
        })
        .collect();
    assert_eq!(info["project"]["packages_from"], "uv.lock");
    assert_eq!(reported, locked);
    assert!(reported.iter().any(|(name, _)| *name == "spakky-fastapi"));
    assert_eq!(info["project"]["plugins"], serde_json::json!(["fastapi"]));
    assert!(info["uv"]["version"].is_string());
}

/// Whether a Docker daemon answers.
fn docker_runs() -> bool {
    Command::new("docker")
        .arg("info")
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .is_ok_and(|status| status.success())
}

fn docker(arguments: &[&str]) -> std::process::Output {
    Command::new("docker")
        .args(arguments)
        .output()
        .expect("run docker")
}

#[test]
#[ignore = "needs uv, the network and, for the build, Docker"]
fn image_of_a_web_project_expect_an_image_whose_container_answers() {
    let scratch = web_project("live-image");
    if !docker_runs() {
        let written = scratch.spakky(&["image", "--project", "app", "--no-build"]);
        assert!(written.status.success(), "{}", stderr(&written));
        assert!(scratch.path("app/Dockerfile").exists());
        eprintln!("Docker is not running: the image was not built");
        return;
    }
    let tag = format!("spakky-cli-live-{}:test", std::process::id());
    let name = format!("spakky-cli-live-{}", std::process::id());
    let port = free_port();

    let built = scratch.spakky(&["image", "--project", "app", "--tag", &tag, "--json"]);
    let started = docker(&[
        "run",
        "--detach",
        "--rm",
        "--name",
        &name,
        "--publish",
        &format!("127.0.0.1:{port}:8000"),
        &tag,
    ]);
    let mut logs = Command::new("docker")
        .args(["logs", "--follow", &name])
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .expect("follow the container");
    let answer = if started.status.success() {
        Some(get_when_up(port, "/greetings/Spakky", &mut logs))
    } else {
        None
    };
    let user = docker(&["exec", &name, "id", "-un"]);
    docker(&["rm", "--force", &name]);
    // The container is gone, so following its log ends too.
    let _ = logs.wait();
    docker(&["rmi", "--force", &tag]);

    assert!(built.status.success(), "{}", stderr(&built));
    assert_eq!(json(&built)["built"], true);
    assert!(started.status.success(), "{}", stderr(&started));
    let answer = answer.expect("an answer");
    assert!(answer.starts_with(OK_STATUS), "{answer}");
    assert!(answer.contains("Spakky"), "{answer}");
    assert_eq!(stdout(&user).trim(), "nonroot");
}
