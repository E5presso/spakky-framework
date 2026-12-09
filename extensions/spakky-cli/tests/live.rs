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
use std::path::Path;
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant};

use support::{Scratch, json, stderr, stdout};

const TEMPLATES: [&str; 5] = ["web", "cli", "worker", "event", "minimal"];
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

/// The answer to `POST <path>` with a JSON body, or None while nothing answers.
fn post(port: u16, path: &str, body: &str) -> Option<String> {
    let mut stream = TcpStream::connect(("127.0.0.1", port)).ok()?;
    stream
        .write_all(
            format!(
                "POST {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
                body.len()
            )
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

#[cfg(unix)]
#[test]
#[ignore = "needs uv and the network"]
fn run_of_an_event_project_expect_placed_order_handled_by_the_event_handler() {
    let scratch = Scratch::new("live-event");
    let created = scratch.spakky(&["init", "app", "--template", "event"]);
    assert!(created.status.success(), "{}", stderr(&created));
    let port = free_port();

    let mut server = Command::new(env!("CARGO_BIN_EXE_spakky"))
        .args(["run", "--project", "app", "--port", &port.to_string()])
        .current_dir(&scratch.root)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .expect("start spakky run");
    let before = get_when_up(port, "/orders", &mut server);
    let placed = post(port, "/orders", r#"{"item": "book"}"#).expect("an answer");
    let after = get(port, "/orders").expect("an answer");
    let stopped = Command::new("kill")
        .args(["-TERM", &server.id().to_string()])
        .status()
        .expect("run kill");
    server.wait().expect("wait for spakky run");

    assert!(stopped.success());
    assert!(before.starts_with(OK_STATUS), "{before}");
    assert!(before.contains(r#"{"order_ids":[]}"#), "{before}");
    assert!(placed.starts_with("HTTP/1.1 201"), "{placed}");
    let order_id = placed
        .rsplit(r#""order_id":""#)
        .next()
        .and_then(|rest| rest.split('"').next())
        .expect("the uid of the order");
    // OrderPlacedHandler ran before the request was answered, and remembered the order.
    assert!(
        after.contains(&format!(r#"{{"order_ids":["{order_id}"]}}"#)),
        "{after}"
    );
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

    scratch.write("app/.env.local", "SECRET=local\n");
    scratch.write("app/.env.production", "SECRET=production\n");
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
    let env_files = docker(&[
        "exec",
        &name,
        "sh",
        "-c",
        "ls -A /app | grep '^\\.env' || true",
    ]);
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
    // `.env.local` and `.env.production` of the project stay out of the image.
    assert_eq!(stdout(&env_files).trim(), ".env.example");
}

/// Starts the entry module of a project the way its run kind does: the
/// module is imported, which starts the application of `web`, `cli` and
/// `worker`; a module with a `main()` instead (`minimal`) has it called.
const START_SCRIPT: &str = "\
import importlib
import sys

module = importlib.import_module(sys.argv[1])
application = getattr(module, 'application', None)
if application is None:
    module.main()
else:
    application.stop()
";
/// How long a project may take to start, installed packages included.
const START_LIMIT: Duration = Duration::from_secs(180);
const DOCUMENTS: [&str; 3] = [
    "../../README.md",
    "../../docs/guides/developer-tools.md",
    "README.md",
];

/// Copy `.env.example` to `.env` and start the entry module of the project in `directory`.
///
/// The error is the end of what the start printed.
fn start(directory: &Path) -> Result<(), String> {
    let example = std::fs::read_to_string(directory.join(".env.example"))
        .map_err(|error| format!("no .env.example: {error}"))?;
    std::fs::write(directory.join(".env"), example).map_err(|error| error.to_string())?;
    let information = Command::new(env!("CARGO_BIN_EXE_spakky"))
        .args(["info", "--json", "--offline", "--project"])
        .arg(directory)
        .env("SPAKKY_CACHE_DIR", directory.join(".no-plugin-list-cache"))
        .output()
        .map_err(|error| error.to_string())?;
    let target = json(&information)["project"]["run"]["target"]
        .as_str()
        .ok_or("the project has no [tool.spakky.run] target")?
        .to_owned();
    let module = target.split(':').next().unwrap_or(&target);
    let log = directory.join("start.log");
    let output = std::fs::File::create(&log).map_err(|error| error.to_string())?;
    let mut child = Command::new("uv")
        .args([
            "run",
            "--env-file",
            ".env",
            "python",
            "-c",
            START_SCRIPT,
            module,
        ])
        .current_dir(directory)
        .stdin(Stdio::null())
        .stdout(output.try_clone().map_err(|error| error.to_string())?)
        .stderr(output)
        .spawn()
        .map_err(|error| error.to_string())?;
    let began = Instant::now();
    let status = loop {
        if let Some(status) = child.try_wait().map_err(|error| error.to_string())? {
            break Some(status);
        }
        if began.elapsed() > START_LIMIT {
            // A start that hangs is a start that failed; the process must not outlive the test.
            let _ = child.kill();
            let _ = child.wait();
            break None;
        }
        std::thread::sleep(Duration::from_millis(100));
    };
    let printed = std::fs::read_to_string(&log).unwrap_or_default();
    let tail = printed
        .lines()
        .rev()
        .take(3)
        .collect::<Vec<_>>()
        .into_iter()
        .rev()
        .collect::<Vec<_>>()
        .join("\n    ");
    match status {
        Some(status) if status.success() => Ok(()),
        Some(status) => Err(format!("{status}\n    {tail}")),
        None => Err(format!("did not start within {START_LIMIT:?}\n    {tail}")),
    }
}

/// Fail with every start that failed, so that one run shows all of them.
fn assert_all_started(failures: &[String]) {
    assert!(
        failures.is_empty(),
        "{} did not start:\n\n{}",
        failures.len(),
        failures.join("\n\n")
    );
}

#[test]
#[ignore = "needs uv and the network"]
fn start_of_every_template_expect_entry_module_that_starts() {
    let mut failures = Vec::new();
    for template in TEMPLATES {
        let scratch = Scratch::new("live-start");
        let output = scratch.spakky(&["init", "app", "--template", template]);
        assert!(output.status.success(), "{template}: {}", stderr(&output));

        if let Err(failure) = start(&scratch.path("app")) {
            failures.push(format!("{template}: {failure}"));
        }
    }
    assert_all_started(&failures);
}

/// A project with one package of the catalog must start, unless the catalog
/// says the package connects to a server when it starts. There is no other
/// list of exceptions.
#[test]
#[ignore = "needs uv and the network"]
fn start_with_each_catalog_package_expect_entry_module_that_starts() {
    let catalog = spakky_cli::catalog::Catalog::load().expect("the catalog");
    let names: Vec<&str> = catalog
        .plugins
        .iter()
        .chain(&catalog.core)
        .filter(|package| package.needs_service.is_none())
        .map(|package| package.name.as_str())
        .collect();
    let mut failures: Vec<String> = Vec::new();

    // A few at a time: each one resolves and installs its own environment.
    for group in names.chunks(6) {
        let results: Vec<Option<String>> = std::thread::scope(|scope| {
            let running: Vec<_> = group
                .iter()
                .map(|name| {
                    scope.spawn(move || {
                        let scratch = Scratch::new("live-start-package");
                        let output =
                            scratch.spakky(&["init", "app", "--template", "minimal", "-p", name]);
                        if !output.status.success() {
                            return Some(format!("{name}: init failed: {}", stderr(&output)));
                        }
                        start(&scratch.path("app"))
                            .err()
                            .map(|failure| format!("{name}: {failure}"))
                    })
                })
                .collect();
            running
                .into_iter()
                .map(|thread| thread.join().expect("the start check"))
                .collect()
        });
        failures.extend(results.into_iter().flatten());
    }
    assert_all_started(&failures);
}

/// One `spakky init`, `spakky add` or `spakky remove` written in a document.
#[derive(Debug, Clone, PartialEq, Eq)]
struct Documented {
    document: &'static str,
    /// The words after `spakky`.
    arguments: Vec<String>,
}

/// The `init`, `add` and `remove` commands in the code blocks of the documents, in the order written.
///
/// A line that only writes files (`--no-sync`, `--dry-run`) creates nothing
/// that starts, and is left out.
fn documented_commands() -> Vec<Documented> {
    let mut commands = Vec::new();
    for document in DOCUMENTS {
        let text = std::fs::read_to_string(Path::new(env!("CARGO_MANIFEST_DIR")).join(document))
            .unwrap_or_else(|error| panic!("read {document}: {error}"));
        let mut in_code = false;
        for line in text.lines() {
            if line.trim_start().starts_with("```") {
                in_code = !in_code;
                continue;
            }
            let command = line.split(" #").next().unwrap_or(line);
            let mut words = command
                .split_whitespace()
                .skip_while(|word| *word != "spakky");
            if !in_code || words.next().is_none() {
                continue;
            }
            let arguments: Vec<String> = words.map(str::to_owned).collect();
            let known = matches!(
                arguments.first().map(String::as_str),
                Some("init" | "add" | "remove")
            );
            let writes_only = arguments
                .iter()
                .any(|argument| argument == "--no-sync" || argument == "--dry-run");
            if known && !writes_only {
                commands.push(Documented {
                    document,
                    arguments,
                });
            }
        }
    }
    commands
}

/// The packages a documented command names: `--plugin` values of `init`, the names of `add` and `remove`.
fn documented_packages(command: &Documented) -> Vec<&str> {
    let arguments: Vec<&str> = command.arguments.iter().map(String::as_str).collect();
    match arguments.first() {
        Some(&"init") => arguments
            .windows(2)
            .filter(|pair| pair[0] == "--plugin" || pair[0] == "-p")
            .map(|pair| pair[1])
            .collect(),
        _ => arguments[1..]
            .iter()
            .copied()
            .filter(|argument| !argument.starts_with('-'))
            .collect(),
    }
}

/// The examples a reader copies must start on a machine with nothing but `uv`.
#[test]
fn documented_commands_expect_examples_in_every_document_and_no_package_that_needs_a_server() {
    let catalog = spakky_cli::catalog::Catalog::load().expect("the catalog");
    let commands = documented_commands();

    for document in DOCUMENTS {
        assert!(
            commands
                .iter()
                .any(|command| command.document == document && command.arguments[0] == "init"),
            "{document} shows no `spakky init`"
        );
    }
    for command in &commands {
        for name in documented_packages(command) {
            let package = catalog
                .package(name)
                .unwrap_or_else(|| panic!("{}: unknown package {name}", command.document));
            assert_eq!(
                package.needs_service,
                None,
                "{}: `spakky {}` names {name}, which does not start without a server",
                command.document,
                command.arguments.join(" ")
            );
        }
    }
}

/// Every documented `init` is run as written and started; the `add` and
/// `remove` lines that follow it in the same document are run on that
/// project, which is started again after each.
#[test]
#[ignore = "needs uv and the network"]
fn start_of_every_documented_example_expect_entry_module_that_starts() {
    let mut failures: Vec<String> = Vec::new();
    let mut scratch = Scratch::new("live-documented");
    let mut project: Option<(&'static str, std::path::PathBuf)> = None;

    for command in documented_commands() {
        let shown = format!(
            "{}: spakky {}",
            command.document,
            command.arguments.join(" ")
        );
        let mut arguments: Vec<String> = command.arguments.clone();
        arguments.push("--json".to_owned());
        if command.arguments[0] == "init" {
            scratch = Scratch::new("live-documented");
        } else {
            match &project {
                Some((document, directory)) if *document == command.document => {
                    arguments.extend(["--project".to_owned(), directory.display().to_string()]);
                }
                _ => panic!("{shown} comes before any `spakky init` of its document"),
            }
        }
        let borrowed: Vec<&str> = arguments.iter().map(String::as_str).collect();
        let output = scratch.spakky(&borrowed);
        assert!(output.status.success(), "{shown}: {}", stderr(&output));
        if command.arguments[0] == "init" {
            let directory = json(&output)["directory"]
                .as_str()
                .expect("the project directory")
                .to_owned();
            project = Some((command.document, scratch.root.join(directory)));
        }
        let (_, directory) = project.as_ref().expect("a project");
        if let Err(failure) = start(directory) {
            failures.push(format!("{shown}: {failure}"));
        }
    }
    assert_all_started(&failures);
}

/// `spakky generate event-handler` in a project without `spakky-event` says
/// `Run `spakky add event` first.`; the project must still start after doing so.
#[test]
#[ignore = "needs uv and the network"]
fn start_after_following_the_hint_of_generate_expect_entry_module_that_starts() {
    let scratch = Scratch::new("live-hint");
    let created = scratch.spakky(&["init", "app", "--template", "minimal"]);
    assert!(created.status.success(), "{}", stderr(&created));
    let run = |arguments: &[&str]| {
        let mut arguments = arguments.to_vec();
        arguments.extend(["--project", "app"]);
        scratch.spakky(&arguments)
    };
    let added = run(&["add", "domain"]);
    assert!(added.status.success(), "{}", stderr(&added));
    let event = run(&["generate", "domain-event", "OrderPlaced"]);
    assert!(event.status.success(), "{}", stderr(&event));
    let refused = run(&["generate", "event-handler", "OrderPlaced"]);
    assert!(
        stderr(&refused).contains("Run `spakky add event` first."),
        "{}",
        stderr(&refused)
    );
    let hinted = run(&["add", "event"]);
    assert!(hinted.status.success(), "{}", stderr(&hinted));
    let handler = run(&["generate", "event-handler", "OrderPlaced"]);
    assert!(handler.status.success(), "{}", stderr(&handler));

    let started = start(&scratch.path("app"));

    assert_all_started(&started.err().into_iter().collect::<Vec<_>>());
}

/// `spakky remove sqlalchemy` keeps `spakky-data` and `spakky-domain`; the
/// project must start with what is left.
#[test]
#[ignore = "needs uv and the network"]
fn start_after_adding_and_removing_sqlalchemy_expect_entry_module_that_starts() {
    let scratch = Scratch::new("live-leftover");
    let created = scratch.spakky(&["init", "app", "--template", "minimal"]);
    assert!(created.status.success(), "{}", stderr(&created));
    let mut failures = Vec::new();

    let added = scratch.spakky(&["add", "sqlalchemy", "--project", "app"]);
    assert!(added.status.success(), "{}", stderr(&added));
    if let Err(failure) = start(&scratch.path("app")) {
        failures.push(format!("after `add sqlalchemy`: {failure}"));
    }
    let removed = scratch.spakky(&["remove", "sqlalchemy", "--project", "app", "--json"]);
    assert!(removed.status.success(), "{}", stderr(&removed));
    assert_eq!(
        support::strings(&json(&removed)["kept_core"]),
        ["spakky-data", "spakky-domain"]
    );
    let manifest = scratch.read("app/pyproject.toml");
    assert!(!manifest.contains("aiosqlite"), "{manifest}");
    if let Err(failure) = start(&scratch.path("app")) {
        failures.push(format!("after `remove sqlalchemy`: {failure}"));
    }

    assert_all_started(&failures);
}
