//! Drives the language server over LSP, as an editor does.

mod common;

use std::collections::{BTreeMap, HashMap};
use std::fs;
use std::thread::{self, JoinHandle};
use std::time::Duration;

use common::{
    CONTRACTS, FINES, FINES_FILE, LENDING_FILE, PAYMENTS, PAYMENTS_FILE, Project, line_in, line_of,
};
use lsp_server::{Connection, Message, Notification, Request, RequestId};
use serde_json::{Value, json};
use spakky_analyzer::server::{file_uri, serve};

const TIMEOUT: Duration = Duration::from_secs(20);
const PODS_REQUEST: &str = "spakky/pods";
const FOCUS_REQUEST: &str = "spakky/eventflow/focus";
const OUTSIDE: &str = "file:///nowhere/else.py";
/// LSP `SymbolKind` numbers.
const SYMBOL_CLASS: u64 = 5;
const SYMBOL_FUNCTION: u64 = 12;
/// Number of pods in the library project.
const POD_COUNT: usize = 19;
/// Column inside the name of a parameter indented by eight spaces.
const PARAMETER_COLUMN: u32 = 8;

/// A client that remembers the diagnostics the server publishes.
struct Editor {
    project: Project,
    client: Connection,
    server: Option<JoinHandle<()>>,
    diagnostics: HashMap<String, Vec<Value>>,
    capabilities: Value,
    requests: i32,
}

impl Editor {
    /// Start the server on the library project and wait for its first analysis.
    fn start() -> Self {
        Self::start_with(json!({"capabilities": {}}))
    }

    /// Start the server with these `initialize` parameters; the root is added to them.
    fn start_with(mut initialize: Value) -> Self {
        let project = Project::write();
        let (server_side, client) = Connection::memory();
        let server = thread::spawn(move || serve(server_side).expect("the server runs"));
        let mut editor = Self {
            project,
            client,
            server: Some(server),
            diagnostics: HashMap::new(),
            capabilities: Value::Null,
            requests: 0,
        };
        let root = file_uri(&editor.project.root);
        initialize["rootUri"] = json!(root);
        let initialized = editor.request("initialize", initialize);
        editor.capabilities = initialized["capabilities"].clone();
        editor.notify("initialized", json!({}));
        editor.analyzed();
        editor
    }

    fn uri(&self, file: &str) -> String {
        file_uri(&self.project.root.join(file))
    }

    fn document(&self, file: &str) -> Value {
        json!({"uri": self.uri(file)})
    }

    fn notify(&self, method: &str, params: Value) {
        let notification = Notification::new(method.to_owned(), params);
        self.client
            .sender
            .send(Message::Notification(notification))
            .expect("the server listens");
    }

    /// Send a request and return its result, remembering diagnostics that arrive meanwhile.
    fn request(&mut self, method: &str, params: Value) -> Value {
        self.requests += 1;
        let id = RequestId::from(self.requests);
        let request = Request::new(id.clone(), method.to_owned(), params);
        self.client
            .sender
            .send(Message::Request(request))
            .expect("the server listens");
        loop {
            if let Message::Response(response) = self.receive() {
                assert_eq!(response.id, id);
                return match response.response_result {
                    Ok(result) => result,
                    Err(error) => panic!("{method} failed: {}", error.message),
                };
            }
        }
    }

    fn receive(&mut self) -> Message {
        let message = self
            .client
            .receiver
            .recv_timeout(TIMEOUT)
            .expect("the server answers");
        if let Message::Notification(notification) = &message
            && notification.method == "textDocument/publishDiagnostics"
        {
            let uri = notification.params["uri"]
                .as_str()
                .expect("a uri")
                .to_owned();
            let diagnostics = notification.params["diagnostics"].as_array().cloned();
            self.diagnostics
                .insert(uri, diagnostics.unwrap_or_default());
        }
        message
    }

    /// Wait until the server has published diagnostics for every file that has some.
    fn analyzed(&mut self) {
        let diagnosed = [LENDING_FILE, PAYMENTS_FILE, FINES_FILE].map(|file| self.uri(file));
        while !diagnosed
            .iter()
            .all(|uri| self.diagnostics.contains_key(uri))
        {
            self.receive();
        }
    }

    /// Wait for the next `spakky/analyzed` notification and return its parameters.
    fn next_analyzed(&mut self) -> Value {
        loop {
            if let Message::Notification(notification) = self.receive()
                && notification.method == "spakky/analyzed"
            {
                return notification.params;
            }
        }
    }

    fn saved(&mut self) {
        self.notify(
            "textDocument/didSave",
            json!({"textDocument": self.document(LENDING_FILE)}),
        );
    }

    fn messages(&self, file: &str) -> Vec<&str> {
        let diagnostics = self
            .diagnostics
            .get(&self.uri(file))
            .expect("diagnostics of the file");
        diagnostics
            .iter()
            .filter_map(|diagnostic| diagnostic["message"].as_str())
            .collect()
    }

    /// Return the request parameters that point at a line of `lending.py`.
    fn at(&self, text: &str, character: u32) -> Value {
        json!({
            "textDocument": self.document(LENDING_FILE),
            "position": {"line": line_of(text) - 1, "character": character},
        })
    }

    fn lines(locations: &Value) -> Vec<u64> {
        let locations = locations.as_array().expect("a list of locations");
        locations
            .iter()
            .map(|location| location["range"]["start"]["line"].as_u64().expect("a line") + 1)
            .collect()
    }

    fn titles(actions: &Value) -> Vec<&str> {
        let actions = actions.as_array().expect("a list of actions");
        actions
            .iter()
            .filter_map(|action| action["title"].as_str())
            .collect()
    }
}

impl Drop for Editor {
    fn drop(&mut self) {
        if thread::panicking() {
            // The server stops by itself when the connection closes.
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
fn implementation_on_parameter_expect_pod_declarations() {
    let mut editor = Editor::start();

    let params = editor.at("loans: ILoanRepository,", PARAMETER_COLUMN);
    let locations = editor.request("textDocument/implementation", params);

    assert_eq!(
        Editor::lines(&locations),
        [
            line_of("class SqlLoanRepository"),
            line_of("class CachedLoanRepository")
        ]
        .map(u64::from)
    );
}

#[test]
fn references_on_handler_expect_publish_calls() {
    let mut editor = Editor::start();

    let mut params = editor.at("async def lend_again", PARAMETER_COLUMN);
    params["context"] = json!({"includeDeclaration": false});
    let locations = editor.request("textDocument/references", params);

    assert_eq!(
        Editor::lines(&locations),
        [u64::from(line_of("await self.bus.send(ReminderSent())"))]
    );
}

#[test]
fn code_lens_expect_pod_and_event_lenses_with_targets() {
    let mut editor = Editor::start();

    let params = json!({"textDocument": editor.document(LENDING_FILE)});
    let lenses = editor.request("textDocument/codeLens", params);

    let lenses = lenses.as_array().expect("a list of lenses");
    let commands = |title: &str| {
        lenses
            .iter()
            .map(|lens| &lens["command"])
            .filter(|command| command["title"] == title)
            .collect::<Vec<_>>()
    };
    assert_eq!(commands("ReminderSent: received by 1 handler").len(), 1);
    let line = line_of("loans: ILoanRepository,") - 1;
    let parameter_lenses = commands("loans ← CachedLoanRepository");
    let command = parameter_lenses
        .iter()
        .find(|command| command["arguments"][1] == line)
        .expect("the lens on the use case's parameter");
    assert_eq!(command["command"], "spakky.showLocations");
    assert_eq!(command["arguments"][0], editor.uri(LENDING_FILE));
    assert_eq!(command["arguments"][2].as_array().map(Vec::len), Some(2));
}

#[test]
fn diagnostics_expect_pod_and_event_findings() {
    let editor = Editor::start();

    let messages = editor.messages(LENDING_FILE);
    assert!(messages.contains(&"No pod in this workspace provides IClock."));
    assert!(messages.contains(&"Pod dependency cycle: Shelf -> Catalog -> Shelf."));
    assert!(
        messages
            .iter()
            .any(|message| message.starts_with("Event cycle: "))
    );
    let diagnostics = &editor.diagnostics[&editor.uri(LENDING_FILE)];
    assert!(
        diagnostics
            .iter()
            .all(|diagnostic| diagnostic["source"] == "spakky")
    );
}

#[test]
fn save_after_fix_expect_diagnostics_replaced() {
    let mut editor = Editor::start();
    let path = editor.project.root.join(LENDING_FILE);
    let text = fs::read_to_string(&path).expect("read lending.py");
    let fixed = text.replace("class IClock(ABC): ...", "@Pod()\nclass IClock(ABC): ...");
    fs::write(&path, fixed).expect("write lending.py");
    editor.diagnostics.clear();

    editor.saved();
    editor.analyzed();

    assert!(
        !editor
            .messages(LENDING_FILE)
            .contains(&"No pod in this workspace provides IClock.")
    );
}

#[test]
fn save_with_syntax_error_expect_last_result_kept() {
    let mut editor = Editor::start();
    fs::write(editor.project.root.join("contracts.py"), "class (:").expect("write contracts.py");

    editor.saved();
    let pods = editor.request(PODS_REQUEST, json!({}));

    assert_eq!(pods["pods"].as_array().map(Vec::len), Some(POD_COUNT));
}

#[test]
fn custom_requests_expect_pod_tree_and_flow_focus() {
    let mut editor = Editor::start();
    let uri = editor.uri(LENDING_FILE);
    let root = file_uri(&editor.project.root);

    let pods = editor.request(PODS_REQUEST, json!({}));
    let line = line_of("async def remind") - 1;
    let focus = editor.request(FOCUS_REQUEST, json!({"uri": uri, "line": line}));
    let outside = editor.request(FOCUS_REQUEST, json!({"uri": OUTSIDE, "line": 0}));

    assert_eq!(pods["root"], root);
    let names: Vec<&str> = pods["pods"]
        .as_array()
        .expect("a list of pods")
        .iter()
        .filter_map(|pod| pod["name"].as_str())
        .collect();
    assert!(names.contains(&"LendBookUseCase") && names.contains(&"audit_log"));
    assert_eq!(focus["node"]["name"], "ReminderHandler.remind");
    assert_eq!(focus["root"], root);
    assert_eq!(outside, Value::Null);
}

#[test]
fn hover_expect_markdown_about_the_parameter_and_the_pod() {
    let mut editor = Editor::start();

    let params = editor.at("loans: ILoanRepository,", PARAMETER_COLUMN);
    let on_parameter = editor.request("textDocument/hover", params);
    let params = editor.at("class CachedLoanRepository", 0);
    let on_pod = editor.request("textDocument/hover", params);
    let params = editor.at("class IClock", 0);
    let elsewhere = editor.request("textDocument/hover", params);
    let outside = editor.request(
        "textDocument/hover",
        json!({"textDocument": {"uri": OUTSIDE}, "position": {"line": 0, "character": 0}}),
    );

    assert_eq!(on_parameter["contents"]["kind"], "markdown");
    let declared = line_of("class CachedLoanRepository");
    let expected = format!(
        "**loans**: `ILoanRepository`\n\nInjects **CachedLoanRepository** ([`lending.py:{declared}`]({}#L{declared}), primary): it is the only `@Primary` among the 2 pods",
        editor.uri(LENDING_FILE)
    );
    let text = on_parameter["contents"]["value"]
        .as_str()
        .expect("the hover text");
    assert!(text.starts_with(&expected), "{text}");
    let text = on_pod["contents"]["value"]
        .as_str()
        .expect("the hover text");
    assert!(text.starts_with("**CachedLoanRepository**: `Repository` pod, primary"));
    assert!(text.contains("Injected into 2 places:"));
    assert_eq!(elsewhere, Value::Null);
    assert_eq!(outside, Value::Null);
}

#[test]
fn code_lens_without_targets_expect_text_only() {
    let mut editor = Editor::start();

    let params = json!({"textDocument": editor.document(LENDING_FILE)});
    let lenses = editor.request("textDocument/codeLens", params);

    let lenses = lenses.as_array().expect("a list of lenses");
    let external = lenses
        .iter()
        .map(|lens| &lens["command"])
        .find(|command| command["title"] == "bus ← IAsyncEventBus, provided outside this workspace")
        .expect("the lens on a parameter provided outside the workspace");
    assert_eq!(external["command"], "");
    assert!(external.get("arguments").is_none());
    assert!(
        lenses
            .iter()
            .all(|lens| lens["command"]["title"] != "pod: injected into 0 places")
    );
}

#[test]
fn code_lens_on_handler_expect_event_flow_command() {
    let mut editor = Editor::start();

    let params = json!({"textDocument": editor.document(LENDING_FILE)});
    let lenses = editor.request("textDocument/codeLens", params);

    let line = line_of("async def remind") - 1;
    let command = lenses
        .as_array()
        .expect("a list of lenses")
        .iter()
        .map(|lens| &lens["command"])
        .find(|command| command["title"] == "Show event flow" && command["arguments"][1] == line)
        .expect("the event flow lens on the handler");
    assert_eq!(command["command"], "spakky.showEventFlow");
    assert_eq!(command["arguments"][0], editor.uri(LENDING_FILE));
}

#[test]
fn code_lens_on_event_class_expect_emitters_and_receivers() {
    let mut editor = Editor::start();

    let params = json!({"textDocument": editor.document("contracts.py")});
    let lenses = editor.request("textDocument/codeLens", params);
    let position = json!({
        "textDocument": editor.document("contracts.py"),
        "position": {"line": line_in("class BookLent", CONTRACTS) - 1, "character": 6},
    });
    let references = editor.request("textDocument/references", position);

    let line = line_in("class BookLent", CONTRACTS) - 1;
    let titles: Vec<&str> = lenses
        .as_array()
        .expect("a list of lenses")
        .iter()
        .filter(|lens| lens["range"]["start"]["line"] == line)
        .filter_map(|lens| lens["command"]["title"].as_str())
        .collect();
    assert_eq!(titles, ["emitted at 1 place", "received by 1 handler"]);
    assert_eq!(
        Editor::lines(&references),
        [
            u64::from(line_of("async def remind")),
            u64::from(line_of("async def lend_again") + 1),
        ]
    );
}

#[test]
fn diagnostics_expect_related_information_for_candidates_and_cycle_members() {
    let editor = Editor::start();

    let related = |file: &str, prefix: &str| -> Vec<(String, u64)> {
        let diagnostic = editor.diagnostics[&editor.uri(file)]
            .iter()
            .find(|diagnostic| {
                diagnostic["message"]
                    .as_str()
                    .is_some_and(|message| message.starts_with(prefix))
            })
            .expect("the diagnostic");
        diagnostic["relatedInformation"]
            .as_array()
            .expect("related information")
            .iter()
            .map(|related| {
                (
                    related["message"].as_str().expect("a message").to_owned(),
                    related["location"]["range"]["start"]["line"]
                        .as_u64()
                        .expect("a line")
                        + 1,
                )
            })
            .collect()
    };
    assert_eq!(
        related(FINES_FILE, "2 pods provide IFineTable"),
        [
            (
                "Candidate: LocalFineTable".to_owned(),
                u64::from(line_in("class LocalFineTable", FINES))
            ),
            (
                "Candidate: RemoteFineTable".to_owned(),
                u64::from(line_in("class RemoteFineTable", FINES))
            ),
        ]
    );
    let pod_cycle = related(LENDING_FILE, "Pod dependency cycle: ");
    assert_eq!(pod_cycle.len(), 1);
    assert!(pod_cycle[0].0.contains(" is injected into "));
    let event_cycle = related(LENDING_FILE, "Event cycle: ");
    assert_eq!(event_cycle.len(), 1);
    assert!(event_cycle[0].0.contains(" emits "));
}

#[test]
fn save_expect_analyzed_notification_saying_whether_the_result_is_current() {
    let mut editor = Editor::start();

    let first = editor.next_analyzed();
    editor.saved();
    let current = editor.next_analyzed();
    fs::write(editor.project.root.join(LENDING_FILE), "def (:").expect("break the file");
    editor.saved();
    let skipped = editor.next_analyzed();

    assert_eq!(first, json!({"current": true}));
    assert_eq!(current, json!({"current": true}));
    assert_eq!(skipped, json!({"current": false}));
}

#[test]
fn workspace_symbol_expect_pods_matching_the_query() {
    let mut editor = Editor::start();

    let matching = editor.request("workspace/symbol", json!({"query": "gateway"}));
    let functions = editor.request("workspace/symbol", json!({"query": "AUDIT"}));
    let everything = editor.request("workspace/symbol", json!({"query": ""}));

    let found: BTreeMap<&str, &Value> = matching
        .as_array()
        .expect("a list of symbols")
        .iter()
        .map(|symbol| (symbol["name"].as_str().expect("a name"), symbol))
        .collect();
    assert_eq!(
        found.keys().copied().collect::<Vec<_>>(),
        ["BankGateway", "CardGateway"]
    );
    let card = found["CardGateway"];
    assert_eq!(card["kind"], SYMBOL_CLASS);
    assert_eq!(card["containerName"], "(shared) · PaymentGateway");
    assert_eq!(card["location"]["uri"], editor.uri(PAYMENTS_FILE));
    assert_eq!(
        card["location"]["range"]["start"]["line"],
        line_in("class CardGateway", PAYMENTS) - 1
    );
    assert_eq!(functions.as_array().map(Vec::len), Some(1));
    assert_eq!(functions[0]["name"], "audit_log");
    assert_eq!(functions[0]["kind"], SYMBOL_FUNCTION);
    assert_eq!(everything.as_array().map(Vec::len), Some(POD_COUNT));
}

#[test]
fn code_action_on_ambiguous_parameter_expect_primary_edit_per_candidate() {
    let mut editor = Editor::start();
    let uri = editor.uri(FINES_FILE);
    let diagnostic = editor.diagnostics[&uri]
        .iter()
        .find(|d| {
            d["message"]
                .as_str()
                .is_some_and(|m| m.starts_with("2 pods provide"))
        })
        .expect("the ambiguous diagnostic")
        .clone();
    let unrelated = json!({
        "range": diagnostic["range"],
        "message": "reported by another tool",
        "source": "other",
    });

    let actions = editor.request(
        "textDocument/codeAction",
        json!({
            "textDocument": {"uri": uri},
            "range": diagnostic["range"],
            "context": {"diagnostics": [unrelated, diagnostic]},
        }),
    );

    assert_eq!(
        diagnostic["range"]["start"]["line"],
        line_in("table: IFineTable", FINES) - 1
    );
    assert_eq!(
        Editor::titles(&actions),
        [
            "Mark LocalFineTable as @Primary",
            "Mark RemoteFineTable as @Primary"
        ]
    );
    let action = &actions[0];
    assert_eq!(action["kind"], "quickfix");
    assert_eq!(action["diagnostics"], json!([diagnostic]));
    let at = |line: u32| json!({"line": line, "character": 0});
    let insertion = |line: u32, text: &str| json!({"range": {"start": at(line), "end": at(line)}, "newText": text});
    assert_eq!(
        action["edit"]["changes"][&uri],
        json!([
            insertion(
                line_in("from stereotypes import Gateway", FINES),
                "from spakky.core.pod.annotations.primary import Primary\n"
            ),
            insertion(line_in("class LocalFineTable", FINES) - 2, "@Primary()\n"),
        ])
    );
}

#[test]
fn code_action_on_shared_line_expect_only_the_diagnosed_parameter() {
    let mut editor = Editor::start();
    let uri = editor.uri(PAYMENTS_FILE);
    let ambiguous: Vec<Value> = editor.diagnostics[&uri]
        .iter()
        .filter(|d| {
            d["message"]
                .as_str()
                .is_some_and(|m| m.starts_with("2 pods provide"))
        })
        .cloned()
        .collect();

    let mut titles: BTreeMap<String, Vec<String>> = BTreeMap::new();
    for diagnostic in ambiguous {
        let message = diagnostic["message"].as_str().expect("a message");
        let requested = message
            .split(" (")
            .next()
            .expect("the start of the message")
            .to_owned();
        let actions = editor.request(
            "textDocument/codeAction",
            json!({
                "textDocument": {"uri": uri},
                "range": diagnostic["range"],
                "context": {"diagnostics": [diagnostic]},
            }),
        );
        titles.insert(
            requested,
            Editor::titles(&actions)
                .into_iter()
                .map(str::to_owned)
                .collect(),
        );
    }

    let none: Vec<String> = Vec::new();
    assert_eq!(
        titles,
        BTreeMap::from([
            ("2 pods provide ILedger".to_owned(), none.clone()),
            (
                "2 pods provide IPaymentGateway".to_owned(),
                vec![
                    "Mark CardGateway as @Primary".to_owned(),
                    "Mark BankGateway as @Primary".to_owned()
                ]
            ),
            ("2 pods provide Receipt".to_owned(), none),
        ])
    );
}

#[test]
fn initialize_expect_hover_symbol_and_code_action_announced() {
    let editor = Editor::start();

    assert_eq!(editor.capabilities["hoverProvider"], true);
    assert_eq!(editor.capabilities["workspaceSymbolProvider"], true);
    assert!(editor.capabilities["codeActionProvider"].is_object());
    assert_eq!(editor.capabilities["inlayHintProvider"], true);
}

#[test]
fn inlay_hint_expect_injected_pod_after_the_parameters_in_range() {
    let mut editor = Editor::start();
    let line = line_of("        loans: ILoanRepository,") - 1;
    let range = |first: u32, last: u32| {
        json!({
            "start": {"line": first, "character": 0},
            "end": {"line": last, "character": 0},
        })
    };

    let params =
        json!({"textDocument": editor.document(LENDING_FILE), "range": range(line, line + 1)});
    let hints = editor.request("textDocument/inlayHint", params);
    let whole = editor.request(
        "textDocument/inlayHint",
        json!({"textDocument": editor.document(LENDING_FILE)}),
    );
    let outside = editor.request(
        "textDocument/inlayHint",
        json!({"textDocument": {"uri": OUTSIDE}, "range": range(0, 1)}),
    );

    let hints = hints.as_array().expect("a list of hints");
    let labels: Vec<&str> = hints
        .iter()
        .filter_map(|hint| hint["label"][0]["value"].as_str())
        .collect();
    assert_eq!(labels, ["← CachedLoanRepository", "← 2 pods, none chosen"]);
    assert_eq!(
        hints[0]["position"],
        json!({"line": line, "character": "        loans: ILoanRepository".len()})
    );
    assert_eq!(hints[0]["paddingLeft"], true);
    assert_eq!(
        hints[0]["label"][0]["location"]["uri"],
        editor.uri(LENDING_FILE)
    );
    assert_eq!(
        hints[0]["label"][0]["location"]["range"]["start"]["line"],
        line_of("class CachedLoanRepository") - 1
    );
    assert_eq!(hints[0]["label"][0]["tooltip"]["kind"], "markdown");
    assert!(hints[1]["label"][0]["location"].is_null());
    assert!(whole.as_array().expect("a list of hints").len() > hints.len());
    assert_eq!(outside, json!([]));
}

#[test]
fn initialization_options_expect_parameter_lenses_and_hints_turned_off() {
    let mut editor = Editor::start_with(json!({
        "capabilities": {},
        "initializationOptions": {"parameterLenses": false, "parameterHints": false},
    }));
    let params = json!({"textDocument": editor.document(LENDING_FILE)});

    let lenses = editor.request("textDocument/codeLens", params.clone());
    let hints = editor.request("textDocument/inlayHint", params);

    let titles: Vec<&str> = lenses
        .as_array()
        .expect("a list of lenses")
        .iter()
        .filter_map(|lens| lens["command"]["title"].as_str())
        .collect();
    assert!(titles.contains(&"pod: injected into 2 places"));
    assert!(titles.iter().all(|title| !title.contains(" ← ")));
    assert_eq!(hints, json!([]));
}

#[test]
fn save_expect_lens_and_hint_refresh_requests_when_the_editor_supports_them() {
    let mut editor = Editor::start_with(json!({
        "capabilities": {"workspace": {
            "codeLens": {"refreshSupport": true},
            "inlayHint": {"refreshSupport": true},
        }},
    }));

    editor.saved();
    let mut methods = Vec::new();
    while methods.len() < 2 {
        if let Message::Request(request) = editor.receive() {
            methods.push(request.method);
        }
    }

    assert_eq!(
        methods,
        ["workspace/codeLens/refresh", "workspace/inlayHint/refresh"]
    );
}

#[test]
fn korean_locale_expect_lenses_hints_hover_and_diagnostics_in_korean() {
    let mut editor = Editor::start_with(json!({"capabilities": {}, "locale": "ko-KR"}));
    let params = json!({"textDocument": editor.document(LENDING_FILE)});

    let lenses = editor.request("textDocument/codeLens", params.clone());
    let hints = editor.request("textDocument/inlayHint", params);
    let hover = editor.request(
        "textDocument/hover",
        editor.at("        loans: ILoanRepository,", PARAMETER_COLUMN),
    );

    let titles: Vec<&str> = lenses
        .as_array()
        .expect("a list of lenses")
        .iter()
        .filter_map(|lens| lens["command"]["title"].as_str())
        .collect();
    for expected in [
        "pod: 2곳에 주입",
        "이벤트 흐름 보기",
        "ReminderSent: 핸들러 1개가 받음",
        "notifier ← 후보 2개, 고를 수 없음",
    ] {
        assert!(titles.contains(&expected), "missing {expected}: {titles:?}");
    }
    let labels: Vec<&str> = hints
        .as_array()
        .expect("a list of hints")
        .iter()
        .filter_map(|hint| hint["label"][0]["value"].as_str())
        .collect();
    assert!(labels.contains(&"← Pod 없음"), "{labels:?}");
    let text = hover["contents"]["value"].as_str().expect("a hover text");
    assert!(text.contains("주입: "), "{text}");
    let messages = editor.messages(LENDING_FILE);
    assert!(
        messages.iter().any(|message| message
            .starts_with("이 워크스페이스에 IClock 타입을 제공하는 Pod가 없습니다.")),
        "{messages:?}"
    );
}

#[test]
fn language_of_locale_expect_korean_only_for_ko() {
    use spakky_analyzer::text::Language;

    assert_eq!(Language::of("ko"), Language::Korean);
    assert_eq!(Language::of("KO_kr"), Language::Korean);
    for locale in ["", "en", "en-US", "kok", "ja"] {
        assert_eq!(Language::of(locale), Language::English, "{locale}");
    }
}

#[test]
fn language_option_expect_it_wins_over_the_locale() {
    let mut editor = Editor::start_with(json!({
        "capabilities": {},
        "locale": "ko",
        "initializationOptions": {"language": "en"},
    }));
    let params = json!({"textDocument": editor.document(LENDING_FILE)});

    let lenses = editor.request("textDocument/codeLens", params);

    let titles: Vec<&str> = lenses
        .as_array()
        .expect("a list of lenses")
        .iter()
        .filter_map(|lens| lens["command"]["title"].as_str())
        .collect();
    assert!(
        titles.contains(&"pod: injected into 2 places"),
        "{titles:?}"
    );
}
