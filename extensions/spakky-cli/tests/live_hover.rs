//! Hovers with what a running application reports, read from a fake actuator on this machine.

use std::fs;
use std::io::{BufRead, BufReader, Write};
use std::net::{TcpListener, TcpStream};
use std::path::PathBuf;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};
use std::thread::{self, JoinHandle};
use std::time::Duration;

use lsp_server::{Connection, Message, Notification, Request, RequestId};
use serde_json::{Value, json};
use spakky_cli::live::{loopback_origin, same_name};
use spakky_cli::server::{file_uri, serve};

const TIMEOUT: Duration = Duration::from_secs(20);
const APP_FILE: &str = "src/shop/app.py";
const APP: &str = r#"from spakky.core.pod.annotations.pod import Pod
from spakky.plugins.fastapi.routes import get, post, websocket
from spakky.plugins.fastapi.stereotypes.api_controller import ApiController


@Pod()
class Clock:
    pass


@Pod()
class Greeter:
    def __init__(self, clock: Clock) -> None:
        self.clock = clock


@ApiController("/greetings")
class GreetingController:
    def __init__(self, greeter: Greeter) -> None:
        self.greeter = greeter

    @get("/{name}")
    async def greet(self, name: str) -> str:
        return name

    @post("")
    async def create(self) -> str:
        return ""

    @websocket("/live")
    async def follow(self, socket: object) -> None:
        return None
"#;

fn pods_json() -> Value {
    json!({"pods": [
        {"name": "clock", "module": "shop.app", "qualname": "Clock", "scope": "singleton",
         "instantiated": true, "elapsed_seconds": 0.0004, "instantiation_count": 1,
         "dependencies": []},
        {"name": "greeter", "module": "shop.app", "qualname": "Greeter", "scope": "singleton",
         "instantiated": true, "elapsed_seconds": 0.0015, "instantiation_count": 1,
         "dependencies": [{"parameter": "clock", "pods": ["clock"]}]},
        {"name": "greeting_controller", "module": "shop.app", "qualname": "GreetingController",
         "scope": "singleton", "instantiated": false, "elapsed_seconds": null,
         "instantiation_count": 0, "dependencies": []}
    ]})
}

fn mappings_json() -> Value {
    json!({"mappings": [
        {"kind": "http", "path": "/greetings/{name}", "methods": ["GET"], "name": "Greet",
         "handler": {"module": "shop.app", "qualname": "GreetingController.greet",
                     "file": "/elsewhere/app.py", "line": 22},
         "metrics": [{"method": "GET", "requests": 3, "server_errors": 1,
                      "average_seconds": 0.0025, "max_seconds": 0.004}]},
        {"kind": "websocket", "path": "/greetings/live", "methods": [], "name": "Follow",
         "handler": {"module": "shop.app", "qualname": "GreetingController.follow",
                     "file": "/elsewhere/app.py", "line": 30},
         "metrics": []}
    ]})
}

/// An actuator on a loopback port that answers `pods` and `mappings` and counts what it is asked.
struct FakeActuator {
    url: String,
    requests: Arc<AtomicUsize>,
    paths: Arc<Mutex<Vec<String>>>,
}

impl FakeActuator {
    fn start(base_path: &str, pods: Value, mappings: Value) -> Self {
        let listener = TcpListener::bind("127.0.0.1:0").expect("bind a loopback port");
        let url = format!("http://{}", listener.local_addr().expect("an address"));
        let requests = Arc::new(AtomicUsize::new(0));
        let paths = Arc::new(Mutex::new(Vec::new()));
        let (counted, seen) = (requests.clone(), paths.clone());
        let pods_path = format!("{base_path}/pods");
        let mappings_path = format!("{base_path}/mappings");
        // The thread ends with the test process; each connection is answered and closed.
        thread::spawn(move || {
            for stream in listener.incoming().flatten() {
                counted.fetch_add(1, Ordering::SeqCst);
                let path = Self::requested_path(&stream);
                seen.lock().expect("the list of paths").push(path.clone());
                let body = if path == pods_path {
                    Some(pods.to_string())
                } else if path == mappings_path {
                    Some(mappings.to_string())
                } else {
                    None
                };
                Self::answer(stream, body);
            }
        });
        Self {
            url,
            requests,
            paths,
        }
    }

    fn requested_path(stream: &TcpStream) -> String {
        let mut reader = BufReader::new(stream);
        let mut first = String::new();
        reader.read_line(&mut first).expect("a request line");
        // Read the headers up to the blank line, so the client sees its request taken.
        let mut header = String::new();
        while reader.read_line(&mut header).is_ok_and(|read| read > 2) {
            header.clear();
        }
        first.split(' ').nth(1).unwrap_or_default().to_owned()
    }

    fn answer(mut stream: TcpStream, body: Option<String>) {
        let response = match body {
            Some(body) => format!(
                "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
                body.len()
            ),
            None => "HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
                .to_owned(),
        };
        let _ = stream.write_all(response.as_bytes());
    }

    fn requests(&self) -> usize {
        self.requests.load(Ordering::SeqCst)
    }
}

static PROJECTS: AtomicUsize = AtomicUsize::new(0);

/// A workspace whose project `shop` holds `APP_FILE`, removed when the test ends.
struct Workspace {
    root: PathBuf,
}

impl Workspace {
    fn write(env: Option<&str>) -> Self {
        let number = PROJECTS.fetch_add(1, Ordering::SeqCst);
        let root = std::env::temp_dir().join(format!(
            "spakky-cli-live-hover-{}-{number}",
            std::process::id()
        ));
        fs::create_dir_all(root.join("src/shop")).expect("create the project");
        fs::write(root.join(APP_FILE), APP).expect("write the module");
        if let Some(env) = env {
            fs::write(root.join(".env"), env).expect("write .env");
        }
        Self {
            root: root.canonicalize().expect("resolve the workspace"),
        }
    }
}

impl Drop for Workspace {
    fn drop(&mut self) {
        // A directory that is already gone needs no removal.
        let _ = fs::remove_dir_all(&self.root);
    }
}

struct Editor {
    workspace: Workspace,
    client: Connection,
    server: Option<JoinHandle<()>>,
    requests: i32,
}

impl Editor {
    fn start(language: &str, env: Option<&str>) -> Self {
        let workspace = Workspace::write(env);
        let (server_side, client) = Connection::memory();
        let server = thread::spawn(move || serve(server_side).expect("the server runs"));
        let mut editor = Self {
            workspace,
            client,
            server: Some(server),
            requests: 0,
        };
        let root = file_uri(&editor.workspace.root);
        editor.request(
            "initialize",
            json!({"capabilities": {}, "rootUri": root, "initializationOptions": {"language": language}}),
        );
        editor.notify("initialized", json!({}));
        editor.wait_for("spakky/analyzed");
        editor
    }

    fn notify(&self, method: &str, params: Value) {
        let notification = Notification::new(method.to_owned(), params);
        self.client
            .sender
            .send(Message::Notification(notification))
            .expect("the server listens");
    }

    fn wait_for(&self, method: &str) {
        loop {
            let message = self
                .client
                .receiver
                .recv_timeout(TIMEOUT)
                .expect("the server answers");
            if let Message::Notification(notification) = message
                && notification.method == method
            {
                return;
            }
        }
    }

    fn request(&mut self, method: &str, params: Value) -> Value {
        self.requests += 1;
        let id = RequestId::from(self.requests);
        let request = Request::new(id.clone(), method.to_owned(), params);
        self.client
            .sender
            .send(Message::Request(request))
            .expect("the server listens");
        loop {
            let message = self
                .client
                .receiver
                .recv_timeout(TIMEOUT)
                .expect("the server answers");
            if let Message::Response(response) = message {
                assert_eq!(response.id, id);
                return response.response_result.expect("the request succeeds");
            }
        }
    }

    /// Tell the server the project runs at `url`; the hover after it is the first that reads it.
    fn running(&mut self, url: &str) {
        let folder = file_uri(&self.workspace.root);
        self.notify(
            "spakky/runningApps",
            json!({"apps": [{"folder": folder, "url": url}]}),
        );
    }

    fn stopped(&mut self) {
        self.notify("spakky/runningApps", json!({"apps": []}));
    }

    /// The Markdown of a hover on the first line that contains `text`, at `column`.
    fn hover(&mut self, text: &str, column: u32) -> String {
        let line = APP
            .lines()
            .position(|line| line.contains(text))
            .unwrap_or_else(|| panic!("no line contains {text:?}"));
        let uri = file_uri(&self.workspace.root.join(APP_FILE));
        let result = self.request(
            "textDocument/hover",
            json!({"textDocument": {"uri": uri}, "position": {"line": line, "character": column}}),
        );
        result["contents"]["value"]
            .as_str()
            .unwrap_or_default()
            .to_owned()
    }
}

impl Drop for Editor {
    fn drop(&mut self) {
        if thread::panicking() {
            return;
        }
        self.request("shutdown", Value::Null);
        self.notify("exit", Value::Null);
        if let Some(server) = self.server.take() {
            server.join().expect("the server stops");
        }
    }
}

#[test]
fn loopback_origin_of_local_addresses_expect_origin() {
    assert_eq!(
        loopback_origin("http://127.0.0.1:8000").as_deref(),
        Some("http://127.0.0.1:8000")
    );
    assert_eq!(
        loopback_origin("http://localhost:8000/").as_deref(),
        Some("http://localhost:8000")
    );
    assert_eq!(
        loopback_origin("http://[::1]:9000").as_deref(),
        Some("http://[::1]:9000")
    );
    assert_eq!(
        loopback_origin("http://[::1]").as_deref(),
        Some("http://[::1]")
    );
}

#[test]
fn loopback_origin_of_other_addresses_expect_none() {
    for url in [
        "https://127.0.0.1:8000",
        "http://10.0.0.5:8000",
        "http://example.com",
        "http://127.0.0.1.example.com:80",
        "http://user@127.0.0.1:8000",
        "http://127.0.0.1:8000/actuator",
        "http://127.0.0.1:99999",
        "http://127.0.0.1:port",
    ] {
        assert_eq!(loopback_origin(url), None, "{url}");
    }
}

#[test]
fn same_name_with_a_source_folder_prefix_expect_match_at_a_dot() {
    assert!(same_name("src.shop.app.Greeter", "shop.app", "Greeter"));
    assert!(same_name("shop.app.Greeter", "shop.app", "Greeter"));
    assert!(!same_name("src.myshop.app.Greeter", "shop.app", "Greeter"));
    assert!(!same_name("src.shop.app.Greeter", "shop.app", "Clock"));
}

#[test]
fn hover_without_a_running_app_expect_no_live_part() {
    let mut editor = Editor::start("en", None);

    let text = editor.hover("class Greeter", 6);

    assert!(text.contains("**Greeter**"), "{text}");
    assert!(!text.contains("Running application"), "{text}");
}

#[test]
fn hover_on_a_pod_expect_creation_time_and_injected_pods() {
    let actuator = FakeActuator::start("/actuator", pods_json(), mappings_json());
    let mut editor = Editor::start("en", None);
    editor.running(&actuator.url);

    let text = editor.hover("class Greeter", 6);

    assert!(text.contains("**Running application**"), "{text}");
    assert!(text.contains("Created in 1.5 ms."), "{text}");
    assert!(text.contains("Injected:"), "{text}");
    // The injected pod links to its declaration.
    assert!(
        text.contains("- `clock` ← **Clock** ([`src/shop/app.py:7`]"),
        "{text}"
    );
}

#[test]
fn hover_on_a_pod_not_created_expect_not_created_yet() {
    let actuator = FakeActuator::start("/actuator", pods_json(), mappings_json());
    let mut editor = Editor::start("en", None);
    editor.running(&actuator.url);

    let text = editor.hover("class GreetingController", 6);

    assert!(text.contains("Not created yet"), "{text}");
}

#[test]
fn hover_on_a_parameter_expect_the_pod_the_running_app_injected() {
    let actuator = FakeActuator::start("/actuator", pods_json(), mappings_json());
    let mut editor = Editor::start("en", None);
    editor.running(&actuator.url);

    let text = editor.hover("def __init__(self, clock: Clock)", 24);

    assert!(
        text.contains("The running application injected **Clock**"),
        "{text}"
    );
}

#[test]
fn hover_on_a_parameter_of_a_pod_not_created_expect_owner_not_created() {
    let actuator = FakeActuator::start("/actuator", pods_json(), mappings_json());
    let mut editor = Editor::start("en", None);
    editor.running(&actuator.url);

    let text = editor.hover("def __init__(self, greeter: Greeter)", 24);

    assert!(
        text.contains("has not created **GreetingController** yet"),
        "{text}"
    );
}

#[test]
fn hover_after_the_source_changed_expect_the_mismatch_said() {
    let pods = json!({"pods": [
        {"name": "greeter", "module": "shop.app", "qualname": "Greeter", "scope": "singleton",
         "instantiated": true, "elapsed_seconds": 0.001, "instantiation_count": 1,
         "dependencies": [{"parameter": "old_clock", "pods": ["clock"]}]}
    ]});
    let actuator = FakeActuator::start("/actuator", pods, mappings_json());
    let mut editor = Editor::start("en", None);
    editor.running(&actuator.url);

    let on_pod = editor.hover("class Clock", 6);
    let on_parameter = editor.hover("def __init__(self, clock: Clock)", 24);

    assert!(
        on_pod.contains("has no pod declared by `Clock`. Restart it"),
        "{on_pod}"
    );
    assert!(
        on_parameter.contains("has no parameter `clock`"),
        "{on_parameter}"
    );
}

#[test]
fn hover_on_a_route_expect_path_and_request_metrics() {
    let actuator = FakeActuator::start("/actuator", pods_json(), mappings_json());
    let mut editor = Editor::start("en", None);
    editor.running(&actuator.url);

    let text = editor.hover("@get(\"/{name}\")", 5);

    assert!(
        text.contains("**GET** `/greetings/{name}`: route handled by `GreetingController.greet`"),
        "{text}"
    );
    assert!(
        text.contains("Served at GET `/greetings/{name}`."),
        "{text}"
    );
    assert!(
        text.contains("- GET: 3 requests, 1 server error (5xx), average 2.5 ms, max 4.0 ms"),
        "{text}"
    );
}

#[test]
fn hover_on_a_route_the_app_does_not_serve_expect_restart_hint() {
    let actuator = FakeActuator::start("/actuator", pods_json(), mappings_json());
    let mut editor = Editor::start("en", None);
    editor.running(&actuator.url);

    let text = editor.hover("async def create", 10);

    assert!(text.contains("**POST** `/greetings`"), "{text}");
    assert!(
        text.contains("does not serve this handler. Restart it"),
        "{text}"
    );
}

#[test]
fn hover_on_a_websocket_expect_where_it_is_served() {
    let actuator = FakeActuator::start("/actuator", pods_json(), mappings_json());
    let mut editor = Editor::start("en", None);
    editor.running(&actuator.url);

    let text = editor.hover("async def follow", 10);

    assert!(text.contains("**WebSocket** `/greetings/live`"), "{text}");
    assert!(
        text.contains("Served at WebSocket `/greetings/live`."),
        "{text}"
    );
}

#[test]
fn hover_on_a_route_without_a_running_app_expect_static_part_only() {
    let mut editor = Editor::start("en", None);

    let text = editor.hover("@get(\"/{name}\")", 5);

    assert!(text.contains("**GET** `/greetings/{name}`"), "{text}");
    assert!(!text.contains("Running application"), "{text}");
}

#[test]
fn hover_in_korean_expect_korean_live_part() {
    let actuator = FakeActuator::start("/actuator", pods_json(), mappings_json());
    let mut editor = Editor::start("ko", None);
    editor.running(&actuator.url);

    let on_pod = editor.hover("class Greeter", 6);
    let on_route = editor.hover("@get(\"/{name}\")", 5);

    assert!(on_pod.contains("**실행 중인 앱**"), "{on_pod}");
    assert!(on_pod.contains("만들어짐: 1.5 ms 걸렸습니다."), "{on_pod}");
    assert!(on_pod.contains("주입된 Pod:"), "{on_pod}");
    assert!(
        on_route.contains("GET: 요청 3건, 서버 오류(5xx) 1건, 평균 2.5 ms, 최대 4.0 ms"),
        "{on_route}"
    );
}

#[test]
fn hovers_within_two_seconds_expect_one_read_of_the_endpoint() {
    let actuator = FakeActuator::start("/actuator", pods_json(), mappings_json());
    let mut editor = Editor::start("en", None);
    editor.running(&actuator.url);

    editor.hover("class Greeter", 6);
    editor.hover("class Clock", 6);

    assert_eq!(actuator.requests(), 1);
}

#[test]
fn running_apps_with_a_remote_address_expect_it_never_read() {
    let actuator = FakeActuator::start("/actuator", pods_json(), mappings_json());
    let mut editor = Editor::start("en", None);
    let remote = actuator.url.replace("127.0.0.1", "192.0.2.1");
    editor.running(&remote);

    let text = editor.hover("class Greeter", 6);

    assert!(!text.contains("Running application"), "{text}");
    assert_eq!(actuator.requests(), 0);
}

#[test]
fn hover_on_an_app_that_does_not_answer_expect_static_part_only() {
    // A port that was bound and released has nothing listening on it.
    let closed = TcpListener::bind("127.0.0.1:0").expect("bind a loopback port");
    let url = format!("http://{}", closed.local_addr().expect("an address"));
    drop(closed);
    let mut editor = Editor::start("en", None);
    editor.running(&url);

    let text = editor.hover("class Greeter", 6);

    assert!(text.contains("**Greeter**"), "{text}");
    assert!(!text.contains("Running application"), "{text}");
}

#[test]
fn hover_after_the_app_stopped_expect_no_live_part() {
    let actuator = FakeActuator::start("/actuator", pods_json(), mappings_json());
    let mut editor = Editor::start("en", None);
    editor.running(&actuator.url);
    editor.hover("class Greeter", 6);
    editor.stopped();

    let text = editor.hover("class Greeter", 6);

    assert!(!text.contains("Running application"), "{text}");
}

#[test]
fn running_app_with_a_base_path_in_env_expect_endpoints_read_there() {
    let actuator = FakeActuator::start("/ops", pods_json(), mappings_json());
    let mut editor = Editor::start("en", Some("SPAKKY_FASTAPI_ACTUATOR_BASE_PATH=ops/\n"));
    editor.running(&actuator.url);

    let text = editor.hover("class Greeter", 6);

    assert!(text.contains("Created in 1.5 ms."), "{text}");
    assert_eq!(
        actuator.paths.lock().expect("the list of paths").as_slice(),
        ["/ops/pods"]
    );
}
