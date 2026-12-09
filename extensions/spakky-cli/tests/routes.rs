//! `spakky routes`: the entry points read from the Python fixtures under `tests/routes`.

mod support;

use std::collections::BTreeMap;

use serde_json::{Value, json};
use spakky_cli::routes::provided;
use support::{Scratch, json as stdout_json, stderr, stdout};

const FIXTURES: [(&str, &str); 8] = [
    ("http.py", include_str!("routes/http.py")),
    ("lookalike.py", include_str!("routes/lookalike.py")),
    ("grpc_service.py", include_str!("routes/grpc_service.py")),
    ("commands.py", include_str!("routes/commands.py")),
    ("handlers.py", include_str!("routes/handlers.py")),
    ("contracts.py", include_str!("routes/contracts.py")),
    ("inherited.py", include_str!("routes/inherited.py")),
    (
        "tests/test_controller.py",
        include_str!("routes/test_controller.py"),
    ),
];

fn application(label: &str) -> Scratch {
    let scratch = Scratch::new(label);
    for (path, text) in FIXTURES {
        scratch.write(&format!("app/{path}"), text);
    }
    scratch
}

/// The routes `spakky routes app --json` lists for one file, each as `kind method path handler`.
fn listed(routes: &Value, file: &str) -> Vec<String> {
    routes["routes"]
        .as_array()
        .expect("routes")
        .iter()
        .filter(|route| route["file"] == file)
        .map(|route| {
            format!(
                "{} {} {} {}.{}{}",
                route["kind"].as_str().expect("kind"),
                route["method"].as_str().unwrap_or("-"),
                route["path"].as_str().unwrap_or("-"),
                route["controller"].as_str().expect("controller"),
                route["handler"].as_str().expect("handler"),
                if route["resolved"] == true { "" } else { " ?" },
            )
        })
        .collect()
}

#[test]
fn routes_of_api_controllers_expect_method_and_prefixed_path_of_every_route_decorator() {
    let scratch = application("routes-http");

    let output = scratch.spakky(&["routes", "app", "--json"]);

    assert!(output.status.success(), "{}", stderr(&output));
    assert_eq!(
        listed(&stdout_json(&output), "http.py"),
        [
            "http GET /orders OrderController.list_orders",
            "http POST /orders OrderController.place",
            "http DELETE /orders/{order_id} OrderController.cancel",
            "http GET /orders/{order_id}/status OrderController.status",
            "http PUT /orders/{order_id}/status OrderController.status",
            "http GET /orders/events OrderController.events",
            "websocket - /orders/live OrderController.live",
            "http GET <dynamic>/items ComputedController.items ?",
            "http - <dynamic>/any ComputedController.any_method ?",
            "http GET /reports<dynamic> ReportController.latest ?",
        ]
    );
}

#[test]
fn routes_expect_file_and_line_of_the_handler_method() {
    let scratch = application("routes-place");

    let routes = stdout_json(&scratch.spakky(&["routes", "app", "--json"]));

    let cancel = routes["routes"]
        .as_array()
        .expect("routes")
        .iter()
        .find(|route| route["handler"] == "cancel")
        .expect("the cancel route");
    assert_eq!(
        cancel,
        &json!({
            "kind": "http",
            "method": "DELETE",
            "path": "/orders/{order_id}",
            "resolved": true,
            "detail": null,
            "controller": "OrderController",
            "handler": "cancel",
            "file": "http.py",
            "line": 20,
            "provided_by": null,
        })
    );
}

#[test]
fn routes_of_decorators_from_other_packages_expect_only_the_frameworks_listed() {
    let scratch = application("routes-lookalike");

    let routes = stdout_json(&scratch.spakky(&["routes", "app", "--json"]));

    assert_eq!(
        listed(&routes, "lookalike.py"),
        [
            "http GET /aliased/by-alias AliasedController.by_alias",
            "http POST /aliased/by-module AliasedController.by_module",
        ]
    );
}

#[test]
fn routes_of_grpc_controllers_expect_package_service_and_method() {
    let scratch = application("routes-grpc");

    let routes = stdout_json(&scratch.spakky(&["routes", "app", "--json"]));

    assert_eq!(
        listed(&routes, "grpc_service.py"),
        [
            "grpc UNARY /shop.v1.AccountService/open_account AccountService.open_account",
            "grpc SERVER_STREAMING /shop.v1.AccountService/watch AccountService.watch",
            "grpc UNARY /shop.v1.Billing/charge BillingController.charge",
            "grpc UNARY /<dynamic>.DynamicService/ping DynamicService.ping ?",
        ]
    );
}

#[test]
fn routes_of_cli_controllers_expect_group_and_command_names_as_typer_derives_them() {
    let scratch = application("routes-cli");

    let routes = stdout_json(&scratch.spakky(&["routes", "app", "--json"]));

    assert_eq!(
        listed(&routes, "commands.py"),
        [
            "cli - orders list OrderCliController.list_orders",
            "cli - orders cancel-all OrderCliController.cancel_all",
            "cli - user-account-commands show UserAccountCommands.show",
            "cli - maintenance vacuum Maintenance.vacuum",
        ]
    );
}

#[test]
fn routes_of_event_and_task_handlers_expect_event_type_task_and_schedule() {
    let scratch = application("routes-handlers");

    let routes = stdout_json(&scratch.spakky(&["routes", "app", "--json"]));

    assert_eq!(
        listed(&routes, "handlers.py"),
        [
            "event - OrderPlaced OrderEventHandler.confirm",
            "task - - ReportTaskHandler.build",
            "schedule - - ReportTaskHandler.refresh",
        ]
    );
    let schedule = routes["routes"]
        .as_array()
        .expect("routes")
        .iter()
        .find(|route| route["kind"] == "schedule")
        .expect("the schedule");
    assert_eq!(schedule["detail"], "interval=timedelta(minutes=5)");
}

#[test]
fn routes_of_a_project_stereotype_and_inherited_methods_expect_them_listed_once() {
    let scratch = application("routes-inherited");

    let routes = stdout_json(&scratch.spakky(&["routes", "app", "--json"]));

    assert_eq!(
        listed(&routes, "inherited.py"),
        [
            "http GET /admin/ping AdminPanelController.ping",
            "http GET /admin/version AdminPanelController.version",
        ]
    );
}

#[test]
fn routes_of_test_code_expect_none() {
    let scratch = application("routes-tests");

    let routes = stdout_json(&scratch.spakky(&["routes", "app", "--json"]));

    assert!(listed(&routes, "tests/test_controller.py").is_empty());
}

#[test]
fn routes_as_table_expect_header_and_one_line_per_route_with_location() {
    let scratch = application("routes-table");

    let output = scratch.spakky(&["routes", "app"]);

    let text = stdout(&output);
    let lines: Vec<&str> = text.lines().collect();
    assert_eq!(
        lines[0].split_whitespace().collect::<Vec<_>>(),
        ["KIND", "METHOD", "PATH", "HANDLER", "LOCATION"]
    );
    assert!(
        lines.iter().any(|line| {
            line.split_whitespace().collect::<Vec<_>>()
                == [
                    "http",
                    "DELETE",
                    "/orders/{order_id}",
                    "OrderController.cancel",
                    "app/http.py:20",
                ]
        }),
        "{text}"
    );
}

#[test]
fn routes_without_argument_expect_current_directory_analyzed() {
    let scratch = Scratch::new("routes-default");
    scratch.write("http.py", include_str!("routes/http.py"));

    let routes = stdout_json(&scratch.spakky(&["routes", "--json"]));

    assert_eq!(routes["root"], ".");
    assert_eq!(listed(&routes, "http.py").len(), 10);
}

#[test]
fn routes_of_a_directory_without_entry_points_expect_empty_list() {
    let scratch = Scratch::new("routes-empty");
    scratch.write("app/plain.py", "class Plain: ...\n");

    let as_json = scratch.spakky(&["routes", "app", "--json"]);
    let as_text = scratch.spakky(&["routes", "app"]);

    assert_eq!(stdout_json(&as_json)["routes"], json!([]));
    assert_eq!(stdout(&as_text), "No entry points found.\n");
}

#[test]
fn routes_of_a_missing_directory_expect_failure_and_json_error() {
    let scratch = Scratch::new("routes-missing");

    let output = scratch.spakky(&["routes", "nowhere", "--json"]);

    assert_eq!(output.status.code(), Some(1));
    assert_eq!(stdout_json(&output)["error"]["kind"], "failure");
}

fn settings(pairs: &[(&str, &str)]) -> BTreeMap<String, String> {
    pairs
        .iter()
        .map(|(name, value)| ((*name).to_owned(), (*value).to_owned()))
        .collect()
}

fn paths(distributions: &[&str], pairs: &[(&str, &str)]) -> Vec<String> {
    let distributions: Vec<String> = distributions.iter().map(|d| (*d).to_owned()).collect();
    provided(&distributions, &settings(pairs))
        .into_iter()
        .map(|route| route.path.expect("a path"))
        .collect()
}

#[test]
fn provided_with_fastapi_expect_actuator_endpoints_at_default_base_path() {
    assert_eq!(
        paths(&["spakky", "spakky-fastapi"], &[]),
        [
            "/actuator/health",
            "/actuator/readiness",
            "/actuator/liveness",
            "/actuator/info",
        ]
    );
}

#[test]
fn provided_without_fastapi_expect_nothing() {
    assert!(paths(&["spakky", "spakky-typer"], &[]).is_empty());
}

#[test]
fn provided_with_actuator_settings_expect_base_path_and_switches_applied() {
    assert_eq!(
        paths(
            &["spakky-fastapi"],
            &[
                ("SPAKKY_FASTAPI_ACTUATOR_BASE_PATH", "internal/"),
                ("SPAKKY_FASTAPI_ACTUATOR_INFO_ENABLED", "False"),
                ("SPAKKY_FASTAPI_ACTUATOR_LIVENESS_ENABLED", "0"),
            ]
        ),
        ["/internal/health", "/internal/readiness"]
    );
    assert_eq!(
        paths(
            &["spakky-fastapi"],
            &[("SPAKKY_FASTAPI_ACTUATOR_BASE_PATH", "/")]
        )[0],
        "/health"
    );
    assert!(
        paths(
            &["spakky-fastapi"],
            &[("SPAKKY_FASTAPI_ACTUATOR_ENABLED", "false")]
        )
        .is_empty()
    );
}

#[test]
fn provided_with_pods_and_mappings_turned_on_expect_them_after_the_others() {
    assert_eq!(
        paths(
            &["spakky-fastapi"],
            &[
                ("SPAKKY_FASTAPI_ACTUATOR_PODS_ENABLED", "true"),
                ("SPAKKY_FASTAPI_ACTUATOR_MAPPINGS_ENABLED", "On"),
                ("SPAKKY_FASTAPI_ACTUATOR_INFO_ENABLED", "false"),
            ]
        ),
        [
            "/actuator/health",
            "/actuator/readiness",
            "/actuator/liveness",
            "/actuator/pods",
            "/actuator/mappings",
        ]
    );
}

#[test]
fn provided_with_pods_set_to_a_false_value_expect_pods_left_out() {
    let paths = paths(
        &["spakky-fastapi"],
        &[("SPAKKY_FASTAPI_ACTUATOR_PODS_ENABLED", "no")],
    );
    assert!(!paths.contains(&"/actuator/pods".to_owned()));
}

#[test]
fn routes_of_a_project_with_fastapi_expect_actuator_endpoints_marked_as_provided() {
    let scratch = Scratch::new("routes-provided");
    scratch.write(
        "pyproject.toml",
        "[project]\nname = \"app\"\ndependencies = [\"spakky-fastapi>=16.0.0\"]\n",
    );
    scratch.write(
        ".env",
        "SPAKKY_FASTAPI_ACTUATOR_BASE_PATH=/ops # where probes look\n",
    );
    scratch.write("src/app/http.py", include_str!("routes/http.py"));

    let routes = stdout_json(&scratch.spakky(&["routes", "--json"]));

    let provided: Vec<&Value> = routes["routes"]
        .as_array()
        .expect("routes")
        .iter()
        .filter(|route| route["provided_by"] == "spakky-fastapi")
        .collect();
    assert_eq!(provided.len(), 4);
    assert_eq!(
        provided[0],
        &json!({
            "kind": "http",
            "method": "GET",
            "path": "/ops/health",
            "resolved": true,
            "detail": null,
            "controller": null,
            "handler": null,
            "file": null,
            "line": null,
            "provided_by": "spakky-fastapi",
        })
    );
}
