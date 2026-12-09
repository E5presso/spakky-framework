//! `init`, `add`, `remove` and `generate`, run as commands in a temporary directory without `uv`.

mod support;

use support::{Scratch, json, stderr, strings};

const FAILURE_EXIT_CODE: i32 = 1;
const USAGE_EXIT_CODE: i32 = 2;
const KINDS: [(&str, &str, &str); 17] = [
    ("entity", "Customer", "src/shop/domain/models/customer.py"),
    ("aggregate", "Order", "src/shop/domain/models/order.py"),
    ("value-object", "money", "src/shop/domain/models/money.py"),
    (
        "domain-event",
        "OrderPlaced",
        "src/shop/domain/events/order_placed.py",
    ),
    (
        "integration-event",
        "order-shipped",
        "src/shop/domain/events/order_shipped_integration_event.py",
    ),
    (
        "usecase",
        "place_order",
        "src/shop/application/usecases/place_order_use_case.py",
    ),
    (
        "command",
        "CancelOrder",
        "src/shop/application/commands/cancel_order_command.py",
    ),
    (
        "query",
        "FindOrders",
        "src/shop/application/queries/find_orders_query.py",
    ),
    (
        "repository",
        "Order",
        "src/shop/infrastructure/repositories/order_repository.py",
    ),
    (
        "controller",
        "Order",
        "src/shop/interfaces/http/order_controller.py",
    ),
    (
        "grpc-controller",
        "Order",
        "src/shop/interfaces/grpc/order_grpc_controller.py",
    ),
    (
        "cli-controller",
        "Order",
        "src/shop/interfaces/cli/order_cli_controller.py",
    ),
    (
        "event-handler",
        "OrderPlaced",
        "src/shop/application/handlers/order_placed_event_handler.py",
    ),
    (
        "task-handler",
        "Report",
        "src/shop/application/handlers/report_task_handler.py",
    ),
    ("aspect", "Audited", "src/shop/aspects/audited_aspect.py"),
    (
        "pod",
        "PriceCalculator",
        "src/shop/application/services/price_calculator.py",
    ),
    (
        "configuration",
        "Payment",
        "src/shop/infrastructure/config/payment_config.py",
    ),
];

/// A `web` project called `shop` with every distribution the generate kinds need.
fn shop(scratch: &Scratch) {
    let output = scratch.spakky(&[
        "init",
        "shop",
        "--template",
        "web",
        "--no-sync",
        "--plugin",
        "sqlalchemy",
        "--plugin",
        "mediator",
        "--plugin",
        "celery",
        "--plugin",
        "grpc",
        "--plugin",
        "typer",
    ]);
    assert!(output.status.success(), "{}", stderr(&output));
    let manifest = scratch.read("shop/pyproject.toml");
    scratch.write(
        "shop/pyproject.toml",
        &manifest.replace(
            "    \"spakky\",\n",
            "    \"spakky\",\n    \"pydantic-settings\",\n",
        ),
    );
}

#[test]
fn init_for_every_template_expect_project_files_and_run_table() {
    let expected = [
        (
            "web",
            "asgi",
            "app.main:api",
            "src/app/interfaces/http/greeting_controller.py",
        ),
        (
            "cli",
            "module",
            "app.main",
            "src/app/interfaces/cli/greeting_cli_controller.py",
        ),
        (
            "worker",
            "celery",
            "app.main:celery",
            "src/app/application/handlers/greeting_task_handler.py",
        ),
        ("minimal", "module", "app.main", "tests/test_bootstrap.py"),
    ];
    for (template, kind, target, example) in expected {
        let scratch = Scratch::new("init");

        let output =
            scratch.spakky(&["init", "app", "--template", template, "--no-sync", "--json"]);
        let report = json(&output);

        assert!(output.status.success(), "{template}: {}", stderr(&output));
        assert_eq!(report["template"], template);
        assert_eq!(report["package"], "app");
        assert_eq!(report["synced"], false);
        assert_eq!(report["run"]["kind"], kind);
        assert_eq!(report["run"]["target"], target);
        let files = strings(&report["files"]);
        for file in [
            "pyproject.toml",
            "README.md",
            ".gitignore",
            ".python-version",
            ".env.example",
            "src/app/__init__.py",
            "src/app/main.py",
            "src/app/bootstrap.py",
            "src/app/application/usecases/greet_use_case.py",
            "tests/conftest.py",
            "tests/application/usecases/test_greet_use_case.py",
            example,
        ] {
            assert!(files.contains(&file), "{template}: {file} is not reported");
        }
        for file in &files {
            assert!(
                scratch.path("app").join(file).is_file(),
                "{template}: {file} was not written"
            );
        }
        let manifest: toml::Table = scratch
            .read("app/pyproject.toml")
            .parse()
            .expect("valid TOML");
        assert_eq!(manifest["tool"]["spakky"]["package"].as_str(), Some("app"));
        assert_eq!(
            manifest["tool"]["spakky"]["run"]["kind"].as_str(),
            Some(kind)
        );
        assert_eq!(
            manifest["tool"]["spakky"]["run"]["target"].as_str(),
            Some(target)
        );
        assert_eq!(scratch.read("app/.python-version"), "3.12\n");
    }
}

#[test]
fn init_event_template_expect_event_flow_files_and_no_greeting() {
    let scratch = Scratch::new("init-event");

    let output = scratch.spakky(&[
        "init",
        "app",
        "--template",
        "event",
        "--package",
        SHORT_PACKAGE,
        "--plugin",
        "logging",
        "--no-sync",
        "--json",
    ]);
    let report = json(&output);

    assert!(output.status.success(), "{}", stderr(&output));
    assert_eq!(report["run"]["kind"], "asgi");
    assert_eq!(report["run"]["target"], "shop.main:api");
    assert_eq!(
        strings(&report["plugins"]),
        ["mediator", "fastapi", "logging"]
    );
    let dependencies = strings(&report["dependencies"]);
    for package in [
        "spakky",
        "spakky-mediator",
        "spakky-fastapi",
        "spakky-event",
        "spakky-domain",
    ] {
        assert!(dependencies.contains(&package), "{package} is not added");
    }
    let files = strings(&report["files"]);
    for file in [
        "src/shop/main.py",
        "src/shop/bootstrap.py",
        "src/shop/domain/models/order.py",
        "src/shop/domain/events/order_placed.py",
        "src/shop/application/usecases/__init__.py",
        "src/shop/application/usecases/place_order_use_case.py",
        "src/shop/application/handlers/order_placed_handler.py",
        "src/shop/application/services/placed_orders.py",
        "src/shop/interfaces/http/order_controller.py",
        "tests/conftest.py",
        "tests/domain/models/test_order.py",
        "tests/application/usecases/test_place_order_use_case.py",
        "tests/application/handlers/test_order_placed_handler.py",
        "tests/interfaces/http/test_order_controller.py",
    ] {
        assert!(files.contains(&file), "{file} is not reported");
        assert!(scratch.path("app").join(file).is_file(), "{file}");
    }
    // The greeting of the other templates is left out: this one has its own use case.
    assert!(
        !files.iter().any(|file| file.contains("greet")),
        "{files:?}"
    );
    let mut sources = Vec::new();
    python_files(&scratch.path("app"), &mut sources);
    for (path, text) in &sources {
        assert!(!text.contains(SPLIT_IMPORT), "{path} splits an import");
        for line in text.lines() {
            assert!(line.chars().count() <= LINE_WIDTH, "{path}: {line}");
        }
    }
    let use_case = scratch.read("app/src/shop/application/usecases/place_order_use_case.py");
    assert!(use_case.contains("await self._publisher.publish(event)"));
    assert!(use_case.contains("    @logged()\n    async def execute("));
    let handler = scratch.read("app/src/shop/application/handlers/order_placed_handler.py");
    assert!(handler.contains("@on_event(OrderPlaced)"));
    let readme = scratch.read("app/README.md");
    assert!(readme.contains("uv run spakky run --watch\n"), "{readme}");
    assert!(readme.contains("## Event flow"), "{readme}");
    // The use case is where the flow begins, and nothing it publishes is unreadable.
    let flow = json(&scratch.spakky(&["events", "app"]));
    let nodes: Vec<(&str, &str)> = flow["nodes"]
        .as_array()
        .expect("nodes")
        .iter()
        .map(|node| {
            (
                node["kind"].as_str().expect("kind"),
                node["name"].as_str().expect("name"),
            )
        })
        .collect();
    assert!(
        nodes.contains(&("entry", "PlaceOrderUseCase.execute")),
        "{nodes:?}"
    );
    assert!(
        nodes.contains(&("on_event", "OrderPlacedHandler.handle")),
        "{nodes:?}"
    );
    let issues: Vec<&str> = flow["issues"]
        .as_array()
        .expect("issues")
        .iter()
        .map(|issue| issue["kind"].as_str().expect("kind"))
        .collect();
    assert!(!issues.contains(&"unresolved_emission"), "{issues:?}");
}

#[test]
fn init_with_plugins_expect_unbounded_dependencies_and_their_environment_variables() {
    let scratch = Scratch::new("init-plugins");

    let output = scratch.spakky(&[
        "init",
        "Shop-Api",
        "--template",
        "web",
        "--plugin",
        "sqlalchemy",
        "--plugin",
        "spakky-logging",
        "--package",
        "shop",
        "--python",
        "3.13",
        "--no-sync",
        "--json",
    ]);
    let report = json(&output);

    assert!(output.status.success(), "{}", stderr(&output));
    assert_eq!(report["project"], "shop-api");
    // An editor reads the directory, so it does not depend on where the command ran.
    assert_eq!(
        report["directory"],
        scratch.path("shop-api").display().to_string()
    );
    assert_eq!(
        strings(&report["plugins"]),
        ["fastapi", "sqlalchemy", "logging"]
    );
    assert_eq!(strings(&report["core"]), ["domain", "data"]);
    let manifest: toml::Table = scratch
        .read("shop-api/pyproject.toml")
        .parse()
        .expect("valid TOML");
    let dependencies: Vec<&str> = manifest["project"]["dependencies"]
        .as_array()
        .expect("dependencies")
        .iter()
        .filter_map(|value| value.as_str())
        .collect();
    assert_eq!(
        dependencies,
        [
            "spakky",
            "spakky-fastapi",
            "spakky-sqlalchemy",
            "spakky-domain",
            "spakky-data",
            "spakky-logging",
            // The driver of the SQLite connection string in `.env.example`.
            "aiosqlite"
        ]
    );
    let development: Vec<&str> = manifest["dependency-groups"]["dev"]
        .as_array()
        .expect("dev dependencies")
        .iter()
        .filter_map(|value| value.as_str())
        .collect();
    assert_eq!(
        development,
        [
            "pytest",
            "pytest-asyncio",
            "ruff",
            "pyrefly",
            // The README runs the project with commands this version brings.
            concat!("spakky-cli>=", env!("CARGO_PKG_VERSION")),
        ]
    );
    assert_eq!(
        manifest["project"]["requires-python"].as_str(),
        Some(">=3.13")
    );
    let environment = scratch.read("shop-api/.env.example");
    assert!(environment.contains("# SPAKKY_FASTAPI_TITLE=\"Spakky API\"\n"));
    assert!(environment.contains(
        "\nSPAKKY_SQLALCHEMY__CONNECTION_STRING=sqlite+aiosqlite:///./app.db\n\
         SPAKKY_SQLALCHEMY__SYNC_CONNECTION_STRING=sqlite+pysqlite:///./app.db\n\
         # SPAKKY_SQLALCHEMY__ECHO=false\n"
    ));
    assert!(environment.contains(
        "# >>> spakky-sqlalchemy\n# SQLite file in the project directory: \
         the application starts without a database server.\n"
    ));
    assert!(
        environment.contains(
            "#   SPAKKY_SQLALCHEMY__CONNECTION_STRING=postgresql+psycopg://user:password@localhost:5432/app\n"
        )
    );
    assert!(environment.contains("# >>> spakky-logging\n"));
    assert!(scratch.read("shop-api/.gitignore").contains("\n*.db\n"));
    assert!(
        scratch
            .read("shop-api/src/shop/application/usecases/greet_use_case.py")
            .contains("@logged()")
    );
}

#[test]
fn init_without_terminal_and_missing_values_expect_usage_failure() {
    let scratch = Scratch::new("init-missing");

    let no_name = scratch.spakky(&["init", "--template", "web", "--no-sync"]);
    let no_template = scratch.spakky(&["init", "app", "--no-sync", "--json"]);

    assert_eq!(no_name.status.code(), Some(USAGE_EXIT_CODE));
    assert!(stderr(&no_name).contains("missing project name"));
    assert_eq!(no_template.status.code(), Some(USAGE_EXIT_CODE));
    assert_eq!(json(&no_template)["error"]["kind"], "usage");
    assert!(stderr(&no_template).contains("--template <web|cli|worker|event|minimal>"));
    assert!(!scratch.path("app").exists());
}

#[test]
fn init_with_unknown_names_expect_suggestion_and_nothing_written() {
    let scratch = Scratch::new("init-unknown");

    let plugin = scratch.spakky(&[
        "init",
        "app",
        "--template",
        "web",
        "--plugin",
        "fastpi",
        "--no-sync",
    ]);
    let template = scratch.spakky(&["init", "app", "--template", "wbe", "--no-sync"]);
    let package = scratch.spakky(&[
        "init",
        "app",
        "--template",
        "web",
        "--package",
        "My-App",
        "--no-sync",
    ]);
    let python = scratch.spakky(&[
        "init",
        "app",
        "--template",
        "web",
        "--python",
        "3.9",
        "--no-sync",
    ]);

    assert_eq!(plugin.status.code(), Some(USAGE_EXIT_CODE));
    assert!(
        stderr(&plugin).contains("did you mean 'fastapi'?"),
        "{}",
        stderr(&plugin)
    );
    assert_eq!(template.status.code(), Some(USAGE_EXIT_CODE));
    assert!(
        stderr(&template).contains("did you mean 'web'?"),
        "{}",
        stderr(&template)
    );
    assert_eq!(package.status.code(), Some(USAGE_EXIT_CODE));
    assert_eq!(python.status.code(), Some(USAGE_EXIT_CODE));
    assert!(!scratch.path("app").exists());
}

#[test]
fn init_into_directory_with_files_expect_failure_unless_forced_and_never_overwritten() {
    let scratch = Scratch::new("init-force");
    scratch.write("app/notes.txt", "mine\n");

    let refused = scratch.spakky(&["init", "app", "--template", "minimal", "--no-sync"]);
    let forced = scratch.spakky(&[
        "init",
        "app",
        "--template",
        "minimal",
        "--no-sync",
        "--force",
    ]);
    let again = scratch.spakky(&[
        "init",
        "app",
        "--template",
        "minimal",
        "--no-sync",
        "--force",
    ]);

    assert_eq!(refused.status.code(), Some(FAILURE_EXIT_CODE));
    assert!(stderr(&refused).contains("--force"));
    assert!(forced.status.success(), "{}", stderr(&forced));
    assert_eq!(scratch.read("app/notes.txt"), "mine\n");
    assert_eq!(again.status.code(), Some(FAILURE_EXIT_CODE));
    assert!(stderr(&again).contains("refusing to overwrite existing files: README.md"));
}

#[cfg(unix)]
#[test]
fn init_with_uv_expect_dependencies_added_by_uv_then_files_tidied() {
    let scratch = Scratch::new("init-uv");
    let uv = scratch.fake_uv(0);

    let output = scratch.spakky_with(
        &[
            "init",
            "app",
            "--template",
            "worker",
            "--plugin",
            "logging",
            "--json",
        ],
        &[("SPAKKY_UV", &uv)],
    );

    assert!(output.status.success(), "{}", stderr(&output));
    assert_eq!(json(&output)["synced"], true);
    let calls = scratch.read("uv.log");
    let calls: Vec<&str> = calls.lines().collect();
    assert_eq!(
        calls[0],
        "add spakky spakky-celery spakky-task spakky-logging"
    );
    assert_eq!(
        calls[1],
        concat!(
            "add --dev pytest pytest-asyncio ruff pyrefly spakky-cli>=",
            env!("CARGO_PKG_VERSION"),
            " celery-types"
        )
    );
    assert!(calls[2].starts_with("run --no-sync ruff check --select I --fix --quiet "));
    assert!(calls[3].starts_with("run --no-sync ruff format --quiet "));
    assert!(calls[3].ends_with(".py"));
    let manifest: toml::Table = scratch
        .read("app/pyproject.toml")
        .parse()
        .expect("valid TOML");
    assert_eq!(
        manifest["project"]["dependencies"].as_array().map(Vec::len),
        Some(0)
    );
}

#[cfg(unix)]
#[test]
fn init_with_failing_or_missing_uv_expect_failure_and_project_removed() {
    let scratch = Scratch::new("init-uv-fails");
    let failing = scratch.fake_uv(3);
    let missing = scratch.path("no-such-uv");

    let failed = scratch.spakky_with(
        &["init", "app", "--template", "web"],
        &[("SPAKKY_UV", &failing)],
    );
    let absent = scratch.spakky_with(
        &["init", "app", "--template", "web"],
        &[("SPAKKY_UV", &missing)],
    );

    assert_eq!(failed.status.code(), Some(FAILURE_EXIT_CODE));
    assert!(stderr(&failed).contains("failed"));
    assert_eq!(absent.status.code(), Some(FAILURE_EXIT_CODE));
    assert!(stderr(&absent).contains("was not found. Install uv"));
    assert!(!scratch.path("app").exists());
}

#[cfg(unix)]
#[test]
fn init_into_existing_directory_with_failing_uv_expect_only_what_this_run_made_removed() {
    let scratch = Scratch::new("init-uv-fails-in-place");
    // A `uv` that leaves an environment and a lock file behind before it fails.
    let failing = scratch.script(
        "uv-leaves",
        "mkdir -p .venv/bin\ntouch .venv/bin/python uv.lock\nexit 3\n",
    );
    scratch.write("empty/.keep", "");
    std::fs::remove_file(scratch.path("empty/.keep")).expect("empty the directory");
    scratch.write("taken/notes.txt", "mine\n");
    scratch.write("taken/uv.lock", "mine\n");

    let empty = scratch.spakky_with(
        &["init", "empty", "--template", "minimal"],
        &[("SPAKKY_UV", &failing)],
    );
    let taken = scratch.spakky_with(
        &["init", "taken", "--template", "minimal", "--force"],
        &[("SPAKKY_UV", &failing)],
    );
    let nested = scratch.spakky_with(
        &["init", "app", "--template", "minimal", "--dir", "d1/d2"],
        &[("SPAKKY_UV", &failing)],
    );

    assert_eq!(empty.status.code(), Some(FAILURE_EXIT_CODE));
    assert_eq!(taken.status.code(), Some(FAILURE_EXIT_CODE));
    assert_eq!(nested.status.code(), Some(FAILURE_EXIT_CODE));
    let left = |directory: &str| {
        let mut names: Vec<String> = std::fs::read_dir(scratch.path(directory))
            .expect("the directory was there before and stays")
            .flatten()
            .map(|entry| entry.file_name().to_string_lossy().into_owned())
            .collect();
        names.sort();
        names
    };
    assert_eq!(left("empty"), Vec::<String>::new());
    assert_eq!(left("taken"), ["notes.txt", "uv.lock"]);
    assert_eq!(scratch.read("taken/uv.lock"), "mine\n");
    assert!(!scratch.path("d1").exists());
}

#[test]
fn add_without_uv_expect_dependencies_appended_in_place_and_environment_block() {
    let scratch = Scratch::new("add");
    scratch.write(
        "pyproject.toml",
        "[project]\nname = \"app\"\ndependencies = [\n    # the framework\n    \"spakky>=16.0.0\",  # core\n]\n\n[tool.other]\nkey = 1  # kept\n",
    );
    scratch.write(".env.example", "APP_NAME=app\n");

    let output = scratch.spakky(&["add", "redis", "spakky-kafka", "--no-sync", "--json"]);
    let report = json(&output);
    let again = scratch.spakky(&["add", "redis", "--no-sync", "--json"]);

    assert!(output.status.success(), "{}", stderr(&output));
    assert_eq!(
        strings(&report["added"]),
        [
            "spakky-redis",
            "spakky-cache",
            "spakky-kafka",
            "spakky-domain",
            "spakky-event"
        ]
    );
    assert!(strings(&report["env"]).contains(&"SPAKKY_KAFKA__BOOTSTRAP_SERVERS"));
    assert_eq!(
        scratch.read("pyproject.toml"),
        "[project]\nname = \"app\"\ndependencies = [\n    # the framework\n    \"spakky>=16.0.0\",  # core\n    \"spakky-redis\",\n    \"spakky-cache\",\n    \"spakky-kafka\",\n    \"spakky-domain\",\n    \"spakky-event\",\n]\n\n[tool.other]\nkey = 1  # kept\n"
    );
    let environment = scratch.read(".env.example");
    assert!(
        environment
            .starts_with("APP_NAME=app\n\n# >>> spakky-redis\n# SPAKKY_REDIS__HOST=localhost\n")
    );
    assert!(environment.contains("\nSPAKKY_KAFKA__BOOTSTRAP_SERVERS=localhost:9092\n"));
    assert_eq!(strings(&json(&again)["added"]).len(), 0);
    assert_eq!(
        strings(&json(&again)["unchanged"]),
        ["spakky-redis", "spakky-cache"]
    );
    assert_eq!(scratch.read(".env.example"), environment);
}

#[test]
fn add_to_inline_and_missing_dependency_arrays_expect_valid_manifest() {
    for manifest in [
        "[project]\nname = \"app\"\ndependencies = [\"spakky\"]\n",
        "[project]\nname = \"app\"\n",
        "[project]\nname = \"app\"\ndependencies = [\n  \"spakky\"\n]\n",
    ] {
        let scratch = Scratch::new("add-shapes");
        scratch.write("pyproject.toml", manifest);

        let output = scratch.spakky(&["add", "logging", "--no-sync"]);

        assert!(output.status.success(), "{}", stderr(&output));
        let written: toml::Table = scratch.read("pyproject.toml").parse().expect("valid TOML");
        let dependencies: Vec<&str> = written["project"]["dependencies"]
            .as_array()
            .expect("dependencies")
            .iter()
            .filter_map(|value| value.as_str())
            .collect();
        assert_eq!(dependencies.last(), Some(&"spakky-logging"), "{manifest}");
    }
}

#[test]
fn add_unknown_plugin_or_outside_a_project_expect_failure_and_no_change() {
    let scratch = Scratch::new("add-unknown");
    let manifest = "[project]\nname = \"app\"\ndependencies = []\n";
    scratch.write("app/pyproject.toml", manifest);

    let unknown = scratch.spakky(&[
        "add",
        "sqlalchmy",
        "--project",
        "app",
        "--no-sync",
        "--json",
    ]);
    let outside = scratch.spakky(&["add", "redis", "--no-sync"]);

    assert_eq!(unknown.status.code(), Some(USAGE_EXIT_CODE));
    assert!(stderr(&unknown).contains("unknown plugin 'sqlalchmy' (did you mean 'sqlalchemy'?)"));
    assert_eq!(json(&unknown)["error"]["kind"], "usage");
    assert_eq!(scratch.read("app/pyproject.toml"), manifest);
    assert!(!scratch.path("app/.env.example").exists());
    assert_eq!(outside.status.code(), Some(FAILURE_EXIT_CODE));
    assert!(stderr(&outside).contains("is not a Python project"));
}

#[test]
fn remove_without_uv_expect_dependency_and_environment_block_gone_and_core_kept() {
    let scratch = Scratch::new("remove");
    scratch.spakky(&[
        "init",
        "app",
        "--template",
        "web",
        "--plugin",
        "redis",
        "--plugin",
        "logging",
        "--no-sync",
    ]);

    let output = scratch.spakky(&[
        "remove",
        "redis",
        "kafka",
        "--project",
        "app",
        "--no-sync",
        "--json",
    ]);
    let report = json(&output);

    assert!(output.status.success(), "{}", stderr(&output));
    assert_eq!(strings(&report["removed"]), ["spakky-redis"]);
    assert_eq!(strings(&report["unchanged"]), ["spakky-kafka"]);
    assert_eq!(strings(&report["kept_core"]), ["spakky-cache"]);
    assert!(strings(&report["env"]).contains(&"SPAKKY_REDIS__HOST"));
    let manifest = scratch.read("app/pyproject.toml");
    assert!(!manifest.contains("\"spakky-redis\""));
    assert!(manifest.contains("    \"spakky-cache\",\n    \"spakky-logging\",\n]"));
    let environment = scratch.read("app/.env.example");
    assert!(!environment.contains("SPAKKY_REDIS__"));
    assert!(environment.contains("# <<< spakky-fastapi\n\n# >>> spakky-logging\n"));
}

#[test]
fn add_and_remove_sqlalchemy_expect_its_driver_added_and_removed_with_it() {
    let scratch = Scratch::new("driver");
    scratch.spakky(&["init", "app", "--template", "minimal", "--no-sync"]);

    let added = scratch.spakky(&[
        "add",
        "sqlalchemy",
        "--project",
        "app",
        "--no-sync",
        "--json",
    ]);
    let again = scratch.spakky(&[
        "add",
        "sqlalchemy",
        "--project",
        "app",
        "--no-sync",
        "--json",
    ]);

    assert_eq!(
        strings(&json(&added)["added"]),
        [
            "spakky-sqlalchemy",
            "spakky-domain",
            "spakky-data",
            "aiosqlite"
        ]
    );
    assert!(strings(&json(&again)["added"]).is_empty());
    assert!(strings(&json(&again)["unchanged"]).contains(&"aiosqlite"));
    assert!(
        scratch
            .read("app/pyproject.toml")
            .contains("    \"aiosqlite\",\n")
    );

    let removed = scratch.spakky(&[
        "remove",
        "sqlalchemy",
        "--project",
        "app",
        "--no-sync",
        "--json",
    ]);

    assert_eq!(
        strings(&json(&removed)["removed"]),
        ["spakky-sqlalchemy", "aiosqlite"]
    );
    for report in [&added, &removed] {
        assert_eq!(json(report)["project"], "app");
        assert_eq!(
            json(report)["directory"],
            scratch.path("app").display().to_string()
        );
    }
    assert_eq!(
        strings(&json(&removed)["kept_core"]),
        ["spakky-data", "spakky-domain"]
    );
    let manifest = scratch.read("app/pyproject.toml");
    assert!(!manifest.contains("aiosqlite") && !manifest.contains("spakky-sqlalchemy"));
    assert!(!scratch.read("app/.env.example").contains("SQLALCHEMY"));
}

#[test]
fn remove_sqlalchemy_from_project_without_its_driver_expect_only_the_plugin_removed() {
    let scratch = Scratch::new("driver");
    scratch.write(
        "pyproject.toml",
        "[project]\nname = \"app\"\ndependencies = [\"spakky-sqlalchemy\", \"psycopg[binary]\"]\n",
    );

    let removed = scratch.spakky(&["remove", "sqlalchemy", "--no-sync", "--json"]);

    assert_eq!(strings(&json(&removed)["removed"]), ["spakky-sqlalchemy"]);
    assert!(scratch.read("pyproject.toml").contains("psycopg[binary]"));
}

#[cfg(unix)]
#[test]
fn add_and_remove_with_uv_expect_uv_called_and_manifest_left_to_it() {
    let scratch = Scratch::new("plugins-uv");
    let manifest = "[project]\nname = \"app\"\ndependencies = [\"spakky\", \"spakky-typer\"]\n";
    scratch.write("pyproject.toml", manifest);
    let uv = scratch.fake_uv(0);

    let added = scratch.spakky_with(&["add", "sqlalchemy", "typer"], &[("SPAKKY_UV", &uv)]);
    let removed = scratch.spakky_with(&["remove", "typer", "--json"], &[("SPAKKY_UV", &uv)]);

    assert!(added.status.success(), "{}", stderr(&added));
    assert!(removed.status.success(), "{}", stderr(&removed));
    assert_eq!(json(&removed)["synced"], true);
    assert_eq!(
        scratch.read("uv.log"),
        "add spakky-sqlalchemy spakky-domain spakky-data aiosqlite\nremove spakky-typer\n"
    );
    assert_eq!(scratch.read("pyproject.toml"), manifest);
    assert!(
        scratch
            .read(".env.example")
            .contains("SPAKKY_SQLALCHEMY__CONNECTION_STRING")
    );
}

#[test]
fn generate_every_kind_expect_source_and_test_files_with_the_class() {
    let scratch = Scratch::new("generate");
    shop(&scratch);

    for (kind, name, source) in KINDS {
        let output = scratch.spakky(&[
            "generate",
            kind,
            name,
            "--project",
            "shop",
            "--no-format",
            "--json",
        ]);
        let report = json(&output);

        assert!(output.status.success(), "{kind}: {}", stderr(&output));
        assert_eq!(report["kind"], kind);
        assert_eq!(report["formatted"], false);
        let files = strings(&report["files"]);
        let test = source.replacen("src/shop/", "tests/", 1);
        let (directory, file) = test.rsplit_once('/').expect("a directory");
        let test = format!("{directory}/test_{file}");
        assert!(
            files.contains(&source),
            "{kind}: {source} is not in {files:?}"
        );
        assert!(
            files.contains(&test.as_str()),
            "{kind}: {test} is not in {files:?}"
        );
        let class = report["name"].as_str().expect("a class name");
        let text = scratch.read(&format!("shop/{source}"));
        assert!(
            text.contains(&format!("class {class}")),
            "{kind}: no class {class}"
        );
        assert!(
            !text.contains("{{") && !text.contains("{%"),
            "{kind}: unrendered template"
        );
        let test_text = scratch.read(&format!("shop/{test}"));
        assert!(
            test_text.contains("def test_") && test_text.contains("_expect_"),
            "{kind}"
        );
        assert!(!test_text.contains("class Test"), "{kind}");
    }
    for package in [
        "domain",
        "domain/models",
        "application/commands",
        "interfaces/grpc",
        "aspects",
    ] {
        assert!(
            scratch
                .path(&format!("shop/src/shop/{package}/__init__.py"))
                .is_file(),
            "{package}"
        );
    }
}

#[test]
fn generate_with_names_in_any_spelling_expect_same_class_and_file() {
    for name in [
        "PlaceOrder",
        "place_order",
        "place-order",
        "PlaceOrderUseCase",
    ] {
        let scratch = Scratch::new("generate-names");
        shop(&scratch);

        let output = scratch.spakky(&[
            "g",
            "use-case",
            name,
            "--project",
            "shop",
            "--no-format",
            "--json",
        ]);
        let report = json(&output);

        assert_eq!(report["name"], "PlaceOrderUseCase", "{name}");
        assert_eq!(
            strings(&report["files"]),
            [
                "src/shop/application/usecases/place_order_use_case.py",
                "tests/application/usecases/test_place_order_use_case.py"
            ],
            "{name}"
        );
    }
}

#[test]
fn generate_with_dry_run_no_test_and_path_expect_listed_files_only() {
    let scratch = Scratch::new("generate-options");
    shop(&scratch);

    let dry = scratch.spakky(&[
        "g",
        "pod",
        "Clock",
        "--project",
        "shop",
        "--dry-run",
        "--json",
    ]);
    let placed = scratch.spakky(&[
        "g",
        "pod",
        "Clock",
        "--project",
        "shop",
        "--path",
        "src/shop/billing/services/",
        "--no-test",
        "--no-format",
        "--json",
    ]);

    assert_eq!(json(&dry)["dry_run"], true);
    assert_eq!(
        strings(&json(&dry)["files"]),
        [
            "src/shop/application/services/__init__.py",
            "src/shop/application/services/clock.py",
            "tests/application/services/test_clock.py"
        ]
    );
    assert!(!scratch.path("shop/src/shop/application/services").exists());
    assert_eq!(
        strings(&json(&placed)["files"]),
        [
            "src/shop/billing/__init__.py",
            "src/shop/billing/services/__init__.py",
            "src/shop/billing/services/clock.py"
        ]
    );
    assert!(!scratch.path("shop/tests/billing").exists());
}

#[test]
fn generate_with_path_beside_the_package_expect_usage_failure_and_nothing_written() {
    let scratch = Scratch::new("generate-path");
    shop(&scratch);

    // `src/shop_extra` starts with the letters of `src/shop` but is another directory.
    for path in ["src/shop_extra/things", "src", "tools", "tests/helpers"] {
        let output = scratch.spakky(&[
            "generate",
            "pod",
            "Clock",
            "--project",
            "shop",
            "--path",
            path,
            "--no-format",
        ]);

        assert_eq!(output.status.code(), Some(2), "{path}");
        assert!(stderr(&output).contains("src/shop/"), "{path}");
    }
    assert!(!scratch.path("shop/src/shop/_extra").exists());
    assert!(!scratch.path("shop/src/shop_extra").exists());
    assert!(!scratch.path("shop/tools").exists());
}

#[test]
fn generate_with_path_of_the_package_itself_expect_file_and_test_at_the_top() {
    let scratch = Scratch::new("generate-path");
    shop(&scratch);

    let output = scratch.spakky(&[
        "generate",
        "pod",
        "Clock",
        "--project",
        "shop",
        "--path",
        "./src/shop",
        "--no-format",
        "--json",
    ]);

    assert_eq!(
        strings(&json(&output)["files"]),
        ["src/shop/clock.py", "tests/test_clock.py"]
    );
    assert_eq!(json(&output)["project"], "shop");
    assert_eq!(
        json(&output)["directory"],
        scratch.path("shop").display().to_string()
    );
    assert!(
        scratch
            .read("shop/tests/test_clock.py")
            .contains("from shop.clock import Clock")
    );
}

#[test]
fn generate_with_backslashes_in_path_expect_files_with_slashes() {
    let scratch = Scratch::new("generate-backslash");
    shop(&scratch);

    let output = scratch.spakky(&[
        "generate",
        "pod",
        "Clock",
        "--project",
        "shop",
        "--path",
        "src\\shop\\things",
        "--no-format",
        "--json",
    ]);

    assert_eq!(
        strings(&json(&output)["files"]),
        [
            "src/shop/things/__init__.py",
            "src/shop/things/clock.py",
            "tests/things/test_clock.py"
        ]
    );
}

#[test]
fn generate_existing_file_expect_failure_and_file_unchanged() {
    let scratch = Scratch::new("generate-exists");
    shop(&scratch);
    scratch.spakky(&["g", "pod", "Clock", "--project", "shop", "--no-format"]);
    scratch.write("shop/src/shop/application/services/clock.py", "# mine\n");

    let output = scratch.spakky(&[
        "g",
        "pod",
        "Clock",
        "--project",
        "shop",
        "--no-format",
        "--json",
    ]);

    assert_eq!(output.status.code(), Some(FAILURE_EXIT_CODE));
    assert_eq!(json(&output)["error"]["kind"], "failure");
    assert!(stderr(&output).contains("refusing to overwrite existing files"));
    assert_eq!(
        scratch.read("shop/src/shop/application/services/clock.py"),
        "# mine\n"
    );
}

#[test]
fn generate_without_required_plugin_expect_failure_that_names_the_command() {
    let scratch = Scratch::new("generate-requires");
    scratch.spakky(&["init", "app", "--template", "minimal", "--no-sync"]);

    let controller = scratch.spakky(&["g", "controller", "Order", "--project", "app"]);
    let entity = scratch.spakky(&["g", "entity", "Order", "--project", "app"]);
    let configuration = scratch.spakky(&["g", "configuration", "Payment", "--project", "app"]);

    assert_eq!(controller.status.code(), Some(FAILURE_EXIT_CODE));
    assert!(
        stderr(&controller).contains("needs spakky-fastapi")
            && stderr(&controller).contains("`spakky add fastapi`")
    );
    assert!(stderr(&entity).contains("`spakky add domain`"));
    assert!(stderr(&configuration).contains("`uv add pydantic-settings`"));
    assert!(!scratch.path("app/src/app/interfaces/http").exists());
}

#[test]
fn generate_for_missing_class_or_bad_arguments_expect_failure() {
    let scratch = Scratch::new("generate-bad");
    shop(&scratch);

    let repository = scratch.spakky(&["g", "repository", "Invoice", "--project", "shop"]);
    let kind = scratch.spakky(&["g", "controler", "Order", "--project", "shop"]);
    let name = scratch.spakky(&["g", "pod", "1st", "--project", "shop"]);
    let suffix = scratch.spakky(&["g", "controller", "Controller", "--project", "shop"]);
    let path = scratch.spakky(&[
        "g",
        "pod",
        "Clock",
        "--project",
        "shop",
        "--path",
        "../elsewhere",
    ]);
    let outside = scratch.spakky(&["g", "pod", "Clock"]);

    assert_eq!(repository.status.code(), Some(FAILURE_EXIT_CODE));
    assert!(stderr(&repository).contains("`spakky generate aggregate Invoice`"));
    assert_eq!(kind.status.code(), Some(USAGE_EXIT_CODE));
    assert!(stderr(&kind).contains("did you mean 'controller'?"));
    assert_eq!(name.status.code(), Some(USAGE_EXIT_CODE));
    assert_eq!(suffix.status.code(), Some(USAGE_EXIT_CODE));
    assert_eq!(path.status.code(), Some(USAGE_EXIT_CODE));
    assert_eq!(outside.status.code(), Some(FAILURE_EXIT_CODE));
}

#[test]
fn generate_in_project_without_spakky_table_expect_failure_that_shows_the_table() {
    let scratch = Scratch::new("generate-table");
    scratch.write(
        "pyproject.toml",
        "[project]\nname = \"app\"\ndependencies = [\"spakky\"]\n",
    );

    let output = scratch.spakky(&["g", "pod", "Clock"]);

    assert_eq!(output.status.code(), Some(FAILURE_EXIT_CODE));
    assert!(stderr(&output).contains("[tool.spakky]\npackage = "));
}

#[test]
fn generate_plugin_expect_package_skeleton_with_entry_point() {
    let scratch = Scratch::new("generate-plugin");

    let output = scratch.spakky(&["g", "plugin", "spakky-acme-pay", "--json"]);
    let report = json(&output);

    assert!(output.status.success(), "{}", stderr(&output));
    assert_eq!(report["name"], "spakky-acme-pay");
    assert_eq!(report["project"], serde_json::Value::Null);
    assert_eq!(report["directory"], scratch.root.display().to_string());
    for file in [
        "spakky-acme-pay/pyproject.toml",
        "spakky-acme-pay/README.md",
        "spakky-acme-pay/.gitignore",
        "spakky-acme-pay/src/spakky/plugins/acme_pay/__init__.py",
        "spakky-acme-pay/src/spakky/plugins/acme_pay/main.py",
        "spakky-acme-pay/src/spakky/plugins/acme_pay/spakky-plugin.toml",
        "spakky-acme-pay/tests/unit/test_main.py",
    ] {
        assert!(strings(&report["files"]).contains(&file), "{file}");
    }
    let described: toml::Table = scratch
        .read("spakky-acme-pay/src/spakky/plugins/acme_pay/spakky-plugin.toml")
        .parse()
        .expect("valid TOML");
    assert_eq!(described["schema"].as_integer(), Some(1));
    assert_eq!(described["category"].as_str(), Some("other"));
    assert_eq!(
        described["description"]["en"].as_str(),
        Some("AcmePay plugin for Spakky framework")
    );
    let manifest: toml::Table = scratch
        .read("spakky-acme-pay/pyproject.toml")
        .parse()
        .expect("valid TOML");
    assert_eq!(
        manifest["project"]["entry-points"]["spakky.plugins"]["spakky-acme-pay"].as_str(),
        Some("spakky.plugins.acme_pay.main:initialize")
    );
    assert!(
        scratch
            .read("spakky-acme-pay/src/spakky/plugins/acme_pay/main.py")
            .contains("def initialize(app: SpakkyApplication) -> None:")
    );
}

#[cfg(unix)]
#[test]
fn generate_with_ruff_available_expect_files_tidied_and_reported_formatted() {
    let scratch = Scratch::new("generate-tidy");
    shop(&scratch);
    std::fs::create_dir(scratch.path("shop/.venv")).expect("create the environment");
    let uv = scratch.fake_uv(0);
    let failing = scratch.fake_uv(1);

    let tidied = scratch.spakky_with(
        &["g", "pod", "Clock", "--project", "shop", "--json"],
        &[("SPAKKY_UV", &uv)],
    );
    let untidied = scratch.spakky_with(
        &["g", "pod", "Timer", "--project", "shop", "--json"],
        &[("SPAKKY_UV", &failing)],
    );

    assert_eq!(json(&tidied)["formatted"], true);
    assert!(untidied.status.success());
    assert_eq!(json(&untidied)["formatted"], false);
    assert!(
        scratch
            .path("shop/src/shop/application/services/timer.py")
            .is_file()
    );
}

#[cfg(unix)]
#[test]
fn generate_in_project_without_environment_expect_uv_not_started_and_not_formatted() {
    let scratch = Scratch::new("generate-no-environment");
    shop(&scratch);
    let uv = scratch.fake_uv(0);

    let output = scratch.spakky_with(
        &["g", "pod", "Clock", "--project", "shop", "--json"],
        &[("SPAKKY_UV", &uv)],
    );

    assert!(output.status.success(), "{}", stderr(&output));
    assert_eq!(json(&output)["formatted"], false);
    assert!(!scratch.path("uv.log").exists(), "uv was started");
    assert!(!scratch.path("shop/.venv").exists());
}

#[cfg(unix)]
#[test]
fn generate_in_workspace_member_expect_environment_of_the_workspace_root_used() {
    let scratch = Scratch::new("generate-workspace");
    shop(&scratch);
    scratch.write(
        "pyproject.toml",
        "[tool.uv.workspace]\nmembers = [\"shop\"]\n",
    );
    std::fs::create_dir(scratch.path(".venv")).expect("create the workspace environment");
    let uv = scratch.fake_uv(0);

    let output = scratch.spakky_with(
        &["g", "pod", "Clock", "--project", "shop", "--json"],
        &[("SPAKKY_UV", &uv)],
    );

    assert_eq!(json(&output)["formatted"], true);
    assert!(scratch.read("uv.log").contains("run --no-sync ruff format"));
}

/// Answers the questions of `spakky init` from a script.
struct Scripted {
    name: &'static str,
    template: usize,
    plugins: Vec<usize>,
    asked: std::cell::RefCell<Vec<String>>,
}

impl spakky_cli::prompt::Prompt for Scripted {
    fn text(&self, question: &str) -> Result<String, spakky_cli::failure::Failure> {
        self.asked.borrow_mut().push(question.to_owned());
        Ok(self.name.to_owned())
    }

    fn one(
        &self,
        question: &str,
        choices: &[String],
    ) -> Result<usize, spakky_cli::failure::Failure> {
        self.asked
            .borrow_mut()
            .push(format!("{question}: {}", choices[self.template]));
        Ok(self.template)
    }

    fn many(
        &self,
        question: &str,
        choices: &[String],
    ) -> Result<Vec<usize>, spakky_cli::failure::Failure> {
        let picked: Vec<&str> = self
            .plugins
            .iter()
            .map(|index| choices[*index].as_str())
            .collect();
        self.asked
            .borrow_mut()
            .push(format!("{question}: {}", picked.join("; ")));
        Ok(self.plugins.clone())
    }
}

fn init_options(scratch: &Scratch) -> spakky_cli::init::InitOptions {
    spakky_cli::init::InitOptions {
        name: None,
        template: None,
        plugins: Vec::new(),
        package: None,
        python: spakky_cli::init::DEFAULT_PYTHON.to_owned(),
        directory: scratch.root.clone(),
        sync: false,
        force: false,
        docker: false,
        dry_run: false,
        contents: false,
    }
}

#[test]
fn init_on_a_terminal_with_missing_values_expect_name_template_and_plugins_asked() {
    let scratch = Scratch::new("init-asked");
    let catalog = spakky_cli::catalog::Catalog::load().expect("load the catalog");
    let templates = spakky_cli::templates::Templates::load().expect("load the templates");
    // The plugin list leaves out the template's own plugin, so index 0 is `grpc`;
    // `typer` and `redis` follow, and index 3 is `sqlalchemy`.
    let prompt = Scripted {
        name: "Shop",
        template: 0,
        plugins: vec![0, 3],
        asked: Default::default(),
    };

    let report = spakky_cli::init::init(
        &init_options(&scratch),
        &catalog,
        &templates,
        &spakky_cli::uv::Uv::locate(),
        Some(&prompt),
    )
    .expect("create the project");

    assert_eq!(report.project, "shop");
    assert_eq!(report.template, "web");
    assert_eq!(report.plugins, ["fastapi", "grpc", "sqlalchemy"]);
    let asked = prompt.asked.borrow();
    assert_eq!(asked.len(), 3);
    assert_eq!(asked[0], "Project name");
    assert!(asked[1].starts_with("Template: web - "));
    assert!(asked[2].contains("grpc (web)") && asked[2].contains("sqlalchemy (data)"));
    assert!(scratch.path("shop/src/shop/main.py").is_file());
}

#[test]
fn questions_of_init_expect_plugins_offered_only_when_name_or_template_is_asked() {
    use spakky_cli::init::{InitOptions, Questions};

    let scratch = Scratch::new("init-questions");
    let given = |name: Option<&str>, template: Option<&str>, plugins: &[&str]| InitOptions {
        name: name.map(str::to_owned),
        template: template.map(str::to_owned),
        plugins: plugins.iter().map(|plugin| (*plugin).to_owned()).collect(),
        ..init_options(&scratch)
    };
    let questions = |name, template, plugins| Questions {
        name,
        template,
        plugins,
    };

    assert_eq!(
        Questions::of(&given(Some("shop"), Some("web"), &[])),
        questions(false, false, false)
    );
    assert_eq!(
        Questions::of(&given(None, None, &[])),
        questions(true, true, true)
    );
    assert_eq!(
        Questions::of(&given(Some("shop"), None, &[])),
        questions(false, true, true)
    );
    assert_eq!(
        Questions::of(&given(None, Some("web"), &[])),
        questions(true, false, true)
    );
    assert_eq!(
        Questions::of(&given(None, None, &["logging"])),
        questions(true, true, false)
    );
}

#[test]
fn init_on_a_terminal_with_name_and_template_expect_no_plugin_question() {
    let scratch = Scratch::new("init-complete");
    let catalog = spakky_cli::catalog::Catalog::load().expect("load the catalog");
    let templates = spakky_cli::templates::Templates::load().expect("load the templates");
    let prompt = Scripted {
        name: "unused",
        template: 0,
        plugins: vec![0],
        asked: Default::default(),
    };
    let options = spakky_cli::init::InitOptions {
        name: Some("shop".to_owned()),
        template: Some("web".to_owned()),
        ..init_options(&scratch)
    };

    let report = spakky_cli::init::init(
        &options,
        &catalog,
        &templates,
        &spakky_cli::uv::Uv::locate(),
        Some(&prompt),
    )
    .expect("create the project");

    assert!(prompt.asked.borrow().is_empty());
    assert_eq!(report.plugins, ["fastapi"]);
}

#[test]
fn init_on_a_terminal_with_every_value_given_expect_nothing_asked() {
    let scratch = Scratch::new("init-not-asked");
    let catalog = spakky_cli::catalog::Catalog::load().expect("load the catalog");
    let templates = spakky_cli::templates::Templates::load().expect("load the templates");
    let prompt = Scripted {
        name: "unused",
        template: 0,
        plugins: Vec::new(),
        asked: Default::default(),
    };
    let options = spakky_cli::init::InitOptions {
        name: Some("app".to_owned()),
        template: Some("cli".to_owned()),
        plugins: vec!["logging".to_owned()],
        ..init_options(&scratch)
    };

    let report = spakky_cli::init::init(
        &options,
        &catalog,
        &templates,
        &spakky_cli::uv::Uv::locate(),
        Some(&prompt),
    )
    .expect("create the project");

    assert_eq!(report.plugins, ["typer", "logging"]);
    assert!(prompt.asked.borrow().is_empty());
}

const LINE_WIDTH: usize = 88;
const TEMPLATES: [&str; 4] = ["web", "cli", "worker", "minimal"];
const SHORT_PACKAGE: &str = "shop";
/// 46 characters: every import of a class from this package is longer than a line.
const LONG_PACKAGE: &str = "an_application_with_a_very_long_package_name_x";
const SPLIT_IMPORT: &str = " import (\n";

/// The Python files below `directory`, with their text.
fn python_files(directory: &std::path::Path, files: &mut Vec<(String, String)>) {
    for entry in std::fs::read_dir(directory).expect("read a directory") {
        let path = entry.expect("read an entry").path();
        if path.is_dir() {
            python_files(&path, files);
        } else if path.extension().is_some_and(|extension| extension == "py") {
            let text = std::fs::read_to_string(&path).expect("read a file");
            files.push((path.display().to_string(), text));
        }
    }
}

#[test]
fn init_with_short_package_expect_every_import_on_one_line() {
    for template in TEMPLATES {
        let scratch = Scratch::new("init-short");

        let output = scratch.spakky(&[
            "init",
            "app",
            "--template",
            template,
            "--package",
            SHORT_PACKAGE,
            "--plugin",
            "logging",
            "--no-sync",
        ]);

        assert!(output.status.success(), "{template}: {}", stderr(&output));
        let mut files = Vec::new();
        python_files(&scratch.path("app"), &mut files);
        assert!(!files.is_empty());
        for (path, text) in &files {
            assert!(!text.contains(SPLIT_IMPORT), "{path} splits an import");
            for line in text.lines() {
                assert!(line.chars().count() <= LINE_WIDTH, "{path}: {line}");
            }
        }
        let entry = scratch.read("app/src/shop/main.py");
        let fixtures = scratch.read("app/tests/conftest.py");
        if template == "minimal" {
            assert!(entry.contains(
                "\nfrom shop.application.usecases.greet_use_case import GreetUseCase\nfrom shop.bootstrap import create_application\n"
            ));
        } else {
            assert!(entry.contains("\nfrom shop.bootstrap import create_application\n"));
        }
        assert!(fixtures.contains("\nfrom shop.bootstrap import create_application\n"));
    }
}

#[test]
fn init_with_long_package_expect_only_imports_over_the_width_split() {
    for template in TEMPLATES {
        let scratch = Scratch::new("init-long");

        let output = scratch.spakky(&[
            "init",
            "app",
            "--template",
            template,
            "--package",
            LONG_PACKAGE,
            "--no-sync",
        ]);

        assert!(output.status.success(), "{template}: {}", stderr(&output));
        let entry = scratch.read(&format!("app/src/{LONG_PACKAGE}/main.py"));
        let fixtures = scratch.read("app/tests/conftest.py");
        let use_case = scratch.read("app/tests/application/usecases/test_greet_use_case.py");
        // 87 columns on one line: it fits.
        assert!(fixtures.contains(&format!(
            "\nfrom {LONG_PACKAGE}.bootstrap import create_application\n"
        )));
        if template != "minimal" {
            assert!(entry.contains(&format!(
                "\nfrom {LONG_PACKAGE}.bootstrap import create_application\n"
            )));
        }
        // 108 columns on one line: one name per line, with a trailing comma.
        assert!(use_case.contains(&format!(
            "\nfrom {LONG_PACKAGE}.application.usecases.greet_use_case import (\n    GreetUseCase,\n)\n"
        )));
    }
}

#[test]
fn generate_with_short_and_long_names_expect_imports_split_only_over_the_width() {
    let scratch = Scratch::new("generate-width");
    shop(&scratch);
    let long = "InternationalShipmentConsignmentReconciliation";

    for (kind, name) in [
        ("aggregate", "Order"),
        ("repository", "Order"),
        ("command", "Pay"),
    ] {
        let output = scratch.spakky(&["generate", kind, name, "--project", "shop", "--no-format"]);
        assert!(output.status.success(), "{kind}: {}", stderr(&output));
    }
    let lengthy = scratch.spakky(&[
        "generate",
        "usecase",
        long,
        "--project",
        "shop",
        "--no-format",
    ]);
    assert!(lengthy.status.success(), "{}", stderr(&lengthy));

    let repository = scratch.read("shop/src/shop/infrastructure/repositories/order_repository.py");
    assert!(repository.contains("\nfrom shop.domain.models.order import Order\n"));
    assert!(repository.contains("    async def get(self, aggregate_id: UUID) -> Order:\n"));
    let repository_test =
        scratch.read("shop/tests/infrastructure/repositories/test_order_repository.py");
    assert!(repository_test.contains(
        "\nfrom shop.infrastructure.repositories.order_repository import OrderRepository\n"
    ));
    let command = scratch.read("shop/src/shop/application/commands/pay_command.py");
    assert!(command.contains("class PayUseCase(IAsyncCommandUseCase[PayCommand, str]):\n"));
    assert!(command.contains("    async def run(self, command: PayCommand) -> str:\n"));
    let mut files = Vec::new();
    python_files(&scratch.path("shop/src/shop/domain"), &mut files);
    python_files(&scratch.path("shop/src/shop/infrastructure"), &mut files);
    python_files(&scratch.path("shop/tests/domain"), &mut files);
    python_files(&scratch.path("shop/tests/infrastructure"), &mut files);
    for (path, text) in &files {
        for line in text.lines() {
            // Only an import from the framework is longer than a line here.
            assert!(
                !(line.starts_with("from shop.") && line.ends_with('(')),
                "{path}: {line}"
            );
        }
    }
    let lengthy_test = scratch.read(
        "shop/tests/application/usecases/test_international_shipment_consignment_reconciliation_use_case.py",
    );
    assert!(lengthy_test.contains(&format!("_use_case import (\n    {long}UseCase,\n)\n")));
}

#[test]
fn generate_in_project_with_its_own_line_length_expect_imports_joined_up_to_it() {
    let scratch = Scratch::new("generate-line-length");
    shop(&scratch);
    let manifest = scratch.read("shop/pyproject.toml");
    scratch.write(
        "shop/pyproject.toml",
        &manifest.replace("[tool.ruff]\n", "[tool.ruff]\nline-length = 160\n"),
    );
    let long = "InternationalShipmentConsignmentReconciliation";

    let output = scratch.spakky(&[
        "generate",
        "usecase",
        long,
        "--project",
        "shop",
        "--no-format",
    ]);

    assert!(output.status.success(), "{}", stderr(&output));
    assert!(
        scratch
            .read("shop/pyproject.toml")
            .contains("line-length = 160")
    );
    let test = scratch.read(
        "shop/tests/application/usecases/test_international_shipment_consignment_reconciliation_use_case.py",
    );
    assert!(test.contains(&format!("_use_case import {long}UseCase\n")));
}

#[test]
fn init_expect_readme_that_runs_the_project_with_the_spakky_commands() {
    for (template, run) in [
        ("web", "uv run spakky run --watch\n"),
        ("cli", "uv run spakky run -- greetings greet Spakky\n"),
        ("worker", "uv run spakky run\n"),
        ("event", "uv run spakky run --watch\n"),
        ("minimal", "uv run spakky run\n"),
    ] {
        let scratch = Scratch::new("init-readme");

        let output = scratch.spakky(&["init", "app", "--template", template, "--no-sync"]);

        let readme = scratch.read("app/README.md");
        assert!(output.status.success(), "{template}: {}", stderr(&output));
        assert!(readme.contains(run), "{template}: {readme}");
        assert!(readme.contains("uv run spakky test "), "{template}");
        assert!(readme.contains("uv run spakky check "), "{template}");
        assert!(!readme.contains("uv run pytest"), "{template}");
    }
}

#[test]
fn init_with_dry_run_expect_files_and_dependencies_listed_and_nothing_written() {
    let scratch = Scratch::new("init-dry-run");

    let dry = scratch.spakky(&[
        "init",
        "my-shop",
        "--template",
        "web",
        "--plugin",
        "sqlalchemy",
        "--docker",
        "--dry-run",
        "--json",
    ]);
    let report = json(&dry);

    assert_eq!(dry.status.code(), Some(0), "{}", stderr(&dry));
    assert_eq!(report["dry_run"], true);
    assert_eq!(report["synced"], false);
    assert_eq!(report["project"], "my-shop");
    assert_eq!(report["package"], "my_shop");
    assert_eq!(strings(&report["plugins"]), ["fastapi", "sqlalchemy"]);
    assert_eq!(
        strings(&report["dependencies"]),
        [
            "spakky",
            "spakky-fastapi",
            "spakky-sqlalchemy",
            "spakky-domain",
            "spakky-data",
            "aiosqlite"
        ]
    );
    assert!(strings(&report["dev_dependencies"]).contains(&"pytest"));
    let files = strings(&report["files"]);
    assert!(files.contains(&"pyproject.toml"));
    assert!(files.contains(&"src/my_shop/main.py"));
    assert!(files.contains(&"Dockerfile"));
    assert!(!scratch.root.join("my-shop").exists());
}

#[test]
fn init_with_dry_run_and_contents_expect_the_text_of_every_file_and_nothing_written() {
    let scratch = Scratch::new("init-dry-run-contents");

    let dry = scratch.spakky(&[
        "init",
        "my-shop",
        "--template",
        "web",
        "--dry-run",
        "--contents",
        "--json",
    ]);
    let report = json(&dry);

    assert_eq!(dry.status.code(), Some(0), "{}", stderr(&dry));
    let contents = report["contents"].as_array().expect("contents");
    let paths: Vec<&str> = contents
        .iter()
        .map(|file| file["path"].as_str().expect("path"))
        .collect();
    assert_eq!(paths, strings(&report["files"]));
    let text_of = |path: &str| {
        contents
            .iter()
            .find(|file| file["path"] == path)
            .and_then(|file| file["content"].as_str())
            .expect("content")
    };
    assert!(text_of("src/my_shop/main.py").contains("my_shop.bootstrap"));
    assert!(text_of("pyproject.toml").contains("\"spakky-fastapi\""));
    assert!(!scratch.root.join("my-shop").exists());
}

#[test]
fn init_with_dry_run_without_contents_expect_no_contents_key() {
    let scratch = Scratch::new("init-dry-run-no-contents");

    let dry = scratch.spakky(&[
        "init",
        "my-shop",
        "--template",
        "web",
        "--dry-run",
        "--json",
    ]);

    assert!(json(&dry).get("contents").is_none());
}

#[test]
fn init_with_contents_without_dry_run_expect_usage_failure() {
    let scratch = Scratch::new("init-contents-alone");

    let output = scratch.spakky(&[
        "init",
        "my-shop",
        "--template",
        "web",
        "--contents",
        "--json",
    ]);

    assert_eq!(output.status.code(), Some(2));
    assert!(!scratch.root.join("my-shop").exists());
}

#[test]
fn init_with_dry_run_into_directory_with_files_expect_the_failure_of_a_real_run() {
    let scratch = Scratch::new("init-dry-run-taken");
    std::fs::create_dir_all(scratch.root.join("shop")).expect("create the directory");
    std::fs::write(scratch.root.join("shop/notes.txt"), "kept").expect("write a file");

    let dry = scratch.spakky(&["init", "shop", "--template", "web", "--dry-run", "--json"]);

    assert_eq!(dry.status.code(), Some(FAILURE_EXIT_CODE));
    assert_eq!(json(&dry)["error"]["kind"], "failure");
    assert!(stderr(&dry).contains("exists and is not empty"));
}

#[test]
fn init_with_python_version_that_is_not_written_as_uv_reads_it_expect_usage_failure() {
    let scratch = Scratch::new("init-python");

    for version in ["3.012", "3.+12", "3.12.1", "3.11", "4.0", "3"] {
        let output = scratch.spakky(&[
            "init",
            "app",
            "--template",
            "minimal",
            "--python",
            version,
            "--no-sync",
        ]);

        assert_eq!(output.status.code(), Some(USAGE_EXIT_CODE), "{version}");
        assert!(!scratch.path("app").exists(), "{version}");
    }
    let accepted = scratch.spakky(&[
        "init",
        "app",
        "--template",
        "minimal",
        "--python",
        "3.13",
        "--no-sync",
    ]);
    assert!(accepted.status.success(), "{}", stderr(&accepted));
}
