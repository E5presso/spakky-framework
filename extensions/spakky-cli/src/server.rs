//! Language server that shows the pods and the event flow of a workspace inside an editor.
//!
//! It analyzes the workspace when the editor connects and on every save, and
//! answers every request from the last analysis that succeeded.

use std::collections::{BTreeMap, BTreeSet};
use std::error::Error;
use std::path::{Path, PathBuf};

use lsp_server::{Connection, Message, Notification, Request, RequestId, Response};
use serde_json::{Value, json};

use crate::events::EventFlow;
use crate::live::Live;
use crate::places::{Finding, LensAction, Place, Severity};
use crate::pods::{PodGraph, PodInfo, PodKind};
use crate::projects::Projects;
use crate::routes::RouteHovers;
use crate::source::load;
use crate::symbols::SymbolTable;
use crate::text::Language;

const SERVER_NAME: &str = "spakky";
const SERVER_VERSION: &str = env!("CARGO_PKG_VERSION");
/// Editor-side command a code lens runs: `(uri, line, locations)`.
const SHOW_LOCATIONS_COMMAND: &str = "spakky.showLocations";
/// Editor-side command the "Show event flow" lens runs: `(uri, line)`.
const SHOW_EVENT_FLOW_COMMAND: &str = "spakky.showEventFlow";
/// Notification after each save: `{current}`, false when the analysis was skipped
/// and requests are still answered from the previous one.
const ANALYZED_NOTIFICATION: &str = "spakky/analyzed";
/// Request for the flow around a line: `{uri, line}` with a 0-based line.
const FOCUS_REQUEST: &str = "spakky/eventflow/focus";
/// Request for every pod with what it needs and where it is injected.
const PODS_REQUEST: &str = "spakky/pods";
/// Notification of the applications the editor started: `{apps: [{folder, url}]}`,
/// with the project folder as a `file://` URI and the address it listens on;
/// an empty list once none runs. Hovers add what these report.
const RUNNING_APPS_NOTIFICATION: &str = "spakky/runningApps";
/// Markdown between the hover of a pod and the hover of a route on one line.
const HOVER_RULE: &str = "\n\n---\n\n";
/// Column past the end of any line, so a range covers the whole line.
const LINE_END: u32 = 10_000;
/// Initialization options, both true unless the editor says otherwise: where
/// the pod a constructor parameter receives is written.
const PARAMETER_LENSES_OPTION: &str = "parameterLenses";
const PARAMETER_HINTS_OPTION: &str = "parameterHints";
/// Initialization option that names the language (`en`, `ko`) instead of the editor's `locale`.
const LANGUAGE_OPTION: &str = "language";
const FILE_SCHEME: &str = "file://";
const SOURCE_SUFFIX: &str = ".py";
const METHOD_NOT_FOUND: i32 = -32601;
/// LSP `DiagnosticSeverity` numbers.
const SEVERITY_ERROR: u8 = 1;
const SEVERITY_WARNING: u8 = 2;
const SEVERITY_INFORMATION: u8 = 3;
/// LSP `SymbolKind` numbers.
const SYMBOL_CLASS: u8 = 5;
const SYMBOL_FUNCTION: u8 = 12;
/// LSP `MessageType.Warning`.
const LOG_WARNING: u8 = 2;
/// LSP `TextDocumentSyncKind.None`: the server reads saved files, not edits.
const SYNC_NONE: u8 = 0;

type Failure = Box<dyn Error + Send + Sync>;

/// The pods, event flow and routes of one analysis.
struct Analysis {
    pods: PodGraph,
    flow: EventFlow,
    routes: RouteHovers,
}

struct Server {
    connection: Connection,
    /// Directory being analyzed, as the editor named it; None when it named none.
    root: Option<PathBuf>,
    /// The same directory with symbolic links resolved, to compare document paths with.
    resolved_root: Option<PathBuf>,
    /// Result of the last analysis that succeeded; None before the first one.
    analysis: Option<Analysis>,
    /// Paths that currently carry diagnostics, so stale ones can be cleared.
    marked: BTreeSet<String>,
    /// The editor re-requests code lenses when asked to.
    refreshes_lenses: bool,
    /// The editor re-requests inlay hints when asked to.
    refreshes_hints: bool,
    /// Whether a lens above each constructor parameter names the pod it receives.
    parameter_lenses: bool,
    /// Whether an inlay hint after each constructor parameter names the pod it receives.
    parameter_hints: bool,
    /// Language of everything the editor shows, from the editor's `locale`.
    language: Language,
    /// The applications the editor started, read for the live part of a hover.
    live: Live,
    next_request: i32,
}

/// Serve the language server over standard input and output until the editor exits.
pub fn run() -> Result<(), Failure> {
    let (connection, threads) = Connection::stdio();
    serve(connection)?;
    threads.join()?;
    Ok(())
}

/// Serve one editor over an open connection until it sends `shutdown` and `exit`.
pub fn serve(connection: Connection) -> Result<(), Failure> {
    let (id, params) = connection.initialize_start()?;
    connection.initialize_finish(
        id,
        json!({
            "capabilities": {
                "textDocumentSync": {"openClose": false, "change": SYNC_NONE, "save": true},
                "implementationProvider": true,
                "referencesProvider": true,
                "codeLensProvider": {"resolveProvider": false},
                "inlayHintProvider": true,
                "hoverProvider": true,
                "workspaceSymbolProvider": true,
                "codeActionProvider": {"codeActionKinds": ["quickfix"]},
            },
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        }),
    )?;
    let root = Server::workspace_root(&params);
    let mut server = Server {
        resolved_root: root
            .as_ref()
            .map(|root| root.canonicalize().unwrap_or(root.clone())),
        root,
        refreshes_lenses: params["capabilities"]["workspace"]["codeLens"]["refreshSupport"]
            .as_bool()
            .unwrap_or(false),
        refreshes_hints: params["capabilities"]["workspace"]["inlayHint"]["refreshSupport"]
            .as_bool()
            .unwrap_or(false),
        parameter_lenses: params["initializationOptions"][PARAMETER_LENSES_OPTION]
            .as_bool()
            .unwrap_or(true),
        parameter_hints: params["initializationOptions"][PARAMETER_HINTS_OPTION]
            .as_bool()
            .unwrap_or(true),
        // The editor's own choice of language wins over the display language it reports.
        language: Language::of(
            params["initializationOptions"][LANGUAGE_OPTION]
                .as_str()
                .or_else(|| params["locale"].as_str())
                .unwrap_or_default(),
        ),
        connection,
        analysis: None,
        marked: BTreeSet::new(),
        live: Live::default(),
        next_request: 0,
    };
    server.analyze()?;
    server.serve()
}

impl Server {
    fn workspace_root(params: &Value) -> Option<PathBuf> {
        let uri = params["rootUri"]
            .as_str()
            .or_else(|| params["workspaceFolders"][0]["uri"].as_str());
        match uri {
            Some(uri) => Self::path_of(uri),
            None => params["rootPath"].as_str().map(PathBuf::from),
        }
    }

    fn serve(&mut self) -> Result<(), Failure> {
        while let Ok(message) = self.connection.receiver.recv() {
            match message {
                Message::Request(request) => {
                    if self.connection.handle_shutdown(&request)? {
                        return Ok(());
                    }
                    let response = self.answer(&request);
                    self.connection.sender.send(Message::Response(response))?;
                }
                Message::Notification(notification) => {
                    if notification.method == "textDocument/didSave" {
                        self.analyze()?;
                        self.refresh_lenses()?;
                    } else if notification.method == RUNNING_APPS_NOTIFICATION {
                        self.running_apps(&notification.params);
                    }
                }
                // The only requests this server sends are the lens and hint refreshes, whose answers are empty.
                Message::Response(_) => {}
            }
        }
        Ok(())
    }

    fn answer(&self, request: &Request) -> Response {
        let params = &request.params;
        let result = match request.method.as_str() {
            "textDocument/implementation" | "textDocument/references" => self.targets(params),
            "textDocument/codeLens" => self.code_lenses(params),
            "textDocument/inlayHint" => self.inlay_hints(params),
            "textDocument/hover" => self.hover(params),
            "workspace/symbol" => self.symbols(params),
            "textDocument/codeAction" => self.code_actions(params),
            FOCUS_REQUEST => self.focus(params),
            PODS_REQUEST => self.pod_tree(),
            other => {
                return Response::new_err(
                    request.id.clone(),
                    METHOD_NOT_FOUND,
                    format!("unsupported request: {other}"),
                );
            }
        };
        Response::new_ok(request.id.clone(), result)
    }

    /// Return the document's path relative to the root and the analysis to answer from.
    ///
    /// None before the first analysis, and for a document outside the root.
    fn document(&self, params: &Value) -> Option<(String, &Analysis)> {
        let uri = params["textDocument"]["uri"]
            .as_str()
            .or_else(|| params["uri"].as_str())?;
        Some((self.relative(uri)?, self.analysis.as_ref()?))
    }

    /// Return the 1-based line and the column of a request's position.
    fn position(params: &Value) -> (u32, u32) {
        let number = |value: &Value| u32::try_from(value.as_u64().unwrap_or(0)).unwrap_or(0);
        (
            number(&params["position"]["line"]) + 1,
            number(&params["position"]["character"]),
        )
    }

    fn targets(&self, params: &Value) -> Value {
        let Some((path, analysis)) = self.document(params) else {
            return json!([]);
        };
        let (line, column) = Self::position(params);
        let mut places = analysis.flow.targets(&path, line);
        places.extend(analysis.pods.targets(&path, line, column));
        places.iter().map(|place| self.location(place)).collect()
    }

    fn code_lenses(&self, params: &Value) -> Value {
        let Some((path, analysis)) = self.document(params) else {
            return json!([]);
        };
        let uri = &params["textDocument"]["uri"];
        analysis
            .pods
            .lenses(&path, self.parameter_lenses)
            .iter()
            .chain(&analysis.flow.lenses(&path))
            .map(|lens| {
                let locations: Vec<Value> = lens
                    .targets
                    .iter()
                    .map(|target| self.location(target))
                    .collect();
                let line = lens.place.line - 1;
                let command = match lens.action {
                    LensAction::ShowEventFlow => json!({
                        "title": lens.title,
                        "command": SHOW_EVENT_FLOW_COMMAND,
                        "arguments": [uri, line],
                    }),
                    // Nowhere to go: an empty command makes the editor show the title as text.
                    LensAction::ShowTargets if locations.is_empty() => {
                        json!({"title": lens.title, "command": ""})
                    }
                    LensAction::ShowTargets => json!({
                        "title": lens.title,
                        "command": SHOW_LOCATIONS_COMMAND,
                        "arguments": [uri, line, locations],
                    }),
                };
                json!({"range": Self::range(&lens.place), "command": command})
            })
            .collect()
    }

    /// Write the pod each constructor parameter receives after the parameter.
    fn inlay_hints(&self, params: &Value) -> Value {
        let Some((path, analysis)) = self.document(params) else {
            return json!([]);
        };
        if !self.parameter_hints {
            return json!([]);
        }
        let line = |value: &Value| value["line"].as_u64().unwrap_or(0);
        let first = line(&params["range"]["start"]);
        // A request without a range asks for the whole file.
        let last = params["range"]["end"]["line"].as_u64().unwrap_or(u64::MAX);
        analysis
            .pods
            .hints(&path)
            .iter()
            .filter(|hint| (first..=last).contains(&u64::from(hint.place.line - 1)))
            .map(|hint| {
                let mut part = json!({
                    "value": hint.label,
                    "tooltip": {"kind": "markdown", "value": self.linked(&hint.tooltip)},
                });
                if let Some(target) = &hint.target {
                    part["location"] = self.location(target);
                }
                json!({
                    "position": {"line": hint.place.line - 1, "character": hint.column},
                    "label": [part],
                    "paddingLeft": true,
                })
            })
            .collect()
    }

    fn hover(&self, params: &Value) -> Value {
        let Some((path, analysis)) = self.document(params) else {
            return Value::Null;
        };
        let (line, column) = Self::position(params);
        // The running application is asked only when the source has something to say here.
        let app = self
            .resolved_root
            .as_ref()
            .and_then(|root| self.live.app_for(&root.join(&path)));
        let mut sections: Vec<String> = Vec::new();
        if let Some(text) = analysis.pods.hover(&path, line, column) {
            let live = app.and_then(|app| self.live.pods(app));
            sections.push(match live {
                Some(live) => analysis
                    .pods
                    .hover_live(&path, line, column, Some(&live))
                    .unwrap_or(text),
                None => text,
            });
        }
        if analysis.routes.holds(&path, line) {
            let live = app.and_then(|app| self.live.mappings(app));
            sections.extend(analysis.routes.hover(&path, line, live.as_deref()));
        }
        if sections.is_empty() {
            return Value::Null;
        }
        let text = sections.join(HOVER_RULE);
        json!({"contents": {"kind": "markdown", "value": self.linked(&text)}})
    }

    /// Take the applications the editor says run now in place of the ones it said before.
    fn running_apps(&mut self, params: &Value) {
        let apps = params["apps"]
            .as_array()
            .into_iter()
            .flatten()
            .filter_map(|app| {
                let folder = Self::path_of(app["folder"].as_str()?)?;
                Some((folder, app["url"].as_str()?.to_owned()))
            })
            .collect();
        self.live.set_apps(apps);
    }

    /// Turn every `` `path:line` `` of a Markdown text into a link that opens that line.
    fn linked(&self, text: &str) -> String {
        let parts: Vec<&str> = text.split('`').collect();
        let mut result = String::with_capacity(text.len());
        for (index, part) in parts.iter().enumerate() {
            // Odd parts are inside a pair of backticks, unless the last backtick is unpaired.
            let quoted = index % 2 == 1 && index + 1 < parts.len();
            let place = part.rsplit_once(':').filter(|(path, line)| {
                path.ends_with(SOURCE_SUFFIX) && line.parse::<u32>().is_ok()
            });
            match (quoted, place) {
                (true, Some((path, line))) => {
                    result.push_str(&format!("[`{part}`]({}#L{line})", self.uri_of(path)));
                }
                (true, None) => result.push_str(&format!("`{part}`")),
                (false, _) if index % 2 == 1 => result.push_str(&format!("`{part}")),
                (false, _) => result.push_str(part),
            }
        }
        result
    }

    fn symbols(&self, params: &Value) -> Value {
        let Some(analysis) = &self.analysis else {
            return json!([]);
        };
        analysis
            .pods
            .symbols(params["query"].as_str().unwrap_or_default())
            .iter()
            .map(|pod| {
                json!({
                    "name": pod.name,
                    "kind": match pod.kind {
                        PodKind::Class => SYMBOL_CLASS,
                        PodKind::Function => SYMBOL_FUNCTION,
                    },
                    "location": self.location(&pod.place),
                    "containerName": format!("{} · {}", pod.service, pod.stereotype),
                })
            })
            .collect()
    }

    fn code_actions(&self, params: &Value) -> Value {
        let Some(analysis) = &self.analysis else {
            return json!([]);
        };
        let diagnostics = params["context"]["diagnostics"].as_array();
        let mut actions = Vec::new();
        for diagnostic in diagnostics.into_iter().flatten() {
            let pod = diagnostic["data"]["pod"].as_str().unwrap_or_default();
            let parameter = diagnostic["data"]["parameter"].as_str().unwrap_or_default();
            for candidate in analysis.pods.primary_fixes(pod, parameter) {
                actions.push(json!({
                    "title": self.language.mark_primary(&candidate.name),
                    "kind": "quickfix",
                    "diagnostics": [diagnostic],
                    "edit": self.mark_primary(candidate),
                }));
            }
        }
        Value::Array(actions)
    }

    fn mark_primary(&self, pod: &PodInfo) -> Value {
        let edits: Vec<Value> = pod
            .mark_primary
            .iter()
            .map(|insertion| {
                let at = json!({"line": insertion.place.line - 1, "character": 0});
                json!({"range": {"start": at, "end": at}, "newText": insertion.text})
            })
            .collect();
        let mut changes = serde_json::Map::new();
        changes.insert(self.uri_of(&pod.place.path), Value::Array(edits));
        json!({"changes": changes})
    }

    fn focus(&self, params: &Value) -> Value {
        let Some((path, analysis)) = self.document(params) else {
            return Value::Null;
        };
        let Some(line) = params["line"]
            .as_u64()
            .and_then(|line| u32::try_from(line).ok())
        else {
            return Value::Null;
        };
        match analysis.flow.focus(&path, line + 1) {
            Some(mut focus) => {
                focus["root"] = json!(self.uri_of(""));
                focus
            }
            None => Value::Null,
        }
    }

    fn pod_tree(&self) -> Value {
        match &self.analysis {
            Some(analysis) => json!({"root": self.uri_of(""), "pods": analysis.pods.tree()}),
            None => Value::Null,
        }
    }

    /// Analyze the workspace again and replace the diagnostics of every file.
    fn analyze(&mut self) -> Result<(), Failure> {
        let Some(root) = &self.root else {
            return Ok(());
        };
        let modules = match load(root, None) {
            Ok(modules) => modules,
            Err(error) => {
                // A file that does not parse while it is being edited keeps the last result.
                self.notify(
                    "window/logMessage",
                    json!({"type": LOG_WARNING, "message": format!("Analysis skipped: {error}")}),
                )?;
                return self.notify(ANALYZED_NOTIFICATION, json!({"current": false}));
            }
        };
        let table = SymbolTable::new(&modules);
        let mut analysis = Analysis {
            pods: PodGraph::analyze_within(&table, &Projects::read(root)),
            flow: EventFlow::analyze(&table),
            routes: RouteHovers::analyze(&table),
        };
        analysis.pods.language = self.language;
        analysis.flow.language = self.language;
        analysis.routes.language = self.language;
        let mut by_path: BTreeMap<String, Vec<Finding>> = BTreeMap::new();
        for finding in analysis
            .pods
            .findings()
            .into_iter()
            .chain(analysis.flow.findings())
        {
            by_path
                .entry(finding.place.path.clone())
                .or_default()
                .push(finding);
        }
        self.analysis = Some(analysis);
        let paths: BTreeSet<&String> = self.marked.iter().chain(by_path.keys()).collect();
        for path in paths {
            let diagnostics: Vec<Value> = by_path
                .get(path)
                .into_iter()
                .flatten()
                .map(|finding| {
                    let mut diagnostic = json!({
                        "range": Self::range(&finding.place),
                        "severity": match finding.severity {
                            Severity::Error => SEVERITY_ERROR,
                            Severity::Warning => SEVERITY_WARNING,
                            Severity::Information => SEVERITY_INFORMATION,
                        },
                        "source": SERVER_NAME,
                        "message": finding.message,
                    });
                    if let Some((pod, parameter)) = &finding.parameter {
                        diagnostic["data"] = json!({"pod": pod, "parameter": parameter});
                    }
                    if !finding.related.is_empty() {
                        diagnostic["relatedInformation"] = finding
                            .related
                            .iter()
                            .map(|related| {
                                json!({
                                    "location": self.location(&related.place),
                                    "message": related.message,
                                })
                            })
                            .collect();
                    }
                    diagnostic
                })
                .collect();
            self.notify(
                "textDocument/publishDiagnostics",
                json!({"uri": self.uri_of(path), "diagnostics": diagnostics}),
            )?;
        }
        self.marked = by_path.into_keys().collect();
        self.notify(ANALYZED_NOTIFICATION, json!({"current": true}))
    }

    fn notify(&self, method: &str, params: Value) -> Result<(), Failure> {
        let notification = Notification::new(method.to_owned(), params);
        self.connection
            .sender
            .send(Message::Notification(notification))?;
        Ok(())
    }

    /// Ask the editor to request the code lenses and inlay hints again, where it supports that.
    fn refresh_lenses(&mut self) -> Result<(), Failure> {
        if self.analysis.is_none() {
            return Ok(());
        }
        let refreshes = [
            (self.refreshes_lenses, "workspace/codeLens/refresh"),
            (self.refreshes_hints, "workspace/inlayHint/refresh"),
        ];
        for (_, method) in refreshes.iter().filter(|(supported, _)| *supported) {
            self.next_request += 1;
            let request = Request::new(
                RequestId::from(self.next_request),
                (*method).to_owned(),
                Value::Null,
            );
            self.connection.sender.send(Message::Request(request))?;
        }
        Ok(())
    }

    /// Return the path of a document relative to the analyzed root.
    ///
    /// None when the document is outside it, or is not a file.
    fn relative(&self, uri: &str) -> Option<String> {
        let path = Self::path_of(uri)?;
        let resolved = path.canonicalize().unwrap_or(path);
        let relative = resolved.strip_prefix(self.resolved_root.as_ref()?).ok()?;
        let parts: Vec<String> = relative
            .components()
            .map(|part| part.as_os_str().to_string_lossy().into_owned())
            .collect();
        Some(parts.join("/"))
    }

    fn location(&self, place: &Place) -> Value {
        json!({"uri": self.uri_of(&place.path), "range": Self::range(place)})
    }

    fn range(place: &Place) -> Value {
        json!({
            "start": {"line": place.line - 1, "character": 0},
            "end": {"line": place.line - 1, "character": LINE_END},
        })
    }

    /// Return the `file://` URI of a path relative to the root; of the root for an empty path.
    fn uri_of(&self, relative: &str) -> String {
        let root = self.root.as_deref().unwrap_or(Path::new(""));
        file_uri(&if relative.is_empty() {
            root.to_path_buf()
        } else {
            root.join(relative)
        })
    }

    /// Return the file path a `file://` URI names; None for any other URI.
    fn path_of(uri: &str) -> Option<PathBuf> {
        let encoded = uri.strip_prefix(FILE_SCHEME)?;
        let mut bytes = Vec::with_capacity(encoded.len());
        let mut rest = encoded.bytes();
        while let Some(byte) = rest.next() {
            if byte != b'%' {
                bytes.push(byte);
                continue;
            }
            let digits = [rest.next()?, rest.next()?];
            let digits = std::str::from_utf8(&digits).ok()?;
            bytes.push(u8::from_str_radix(digits, 16).ok()?);
        }
        let text = String::from_utf8(bytes).ok()?;
        let drive = text.as_bytes().get(1..3);
        let has_drive = drive.is_some_and(|d| d[0].is_ascii_alphabetic() && d[1] == b':');
        // `/C:/project` names `C:/project`.
        Some(PathBuf::from(if has_drive {
            &text[1..]
        } else {
            text.as_str()
        }))
    }
}

/// Return the `file://` URI of a path.
pub fn file_uri(path: &Path) -> String {
    let mut text = path.to_string_lossy().replace('\\', "/");
    if !text.starts_with('/') {
        // A Windows path starts with a drive letter, which a file URI puts after a slash.
        text.insert(0, '/');
    }
    let mut uri = String::from(FILE_SCHEME);
    for byte in text.bytes() {
        if byte.is_ascii_alphanumeric() || b"_.-~/:".contains(&byte) {
            uri.push(char::from(byte));
        } else {
            uri.push_str(&format!("%{byte:02X}"));
        }
    }
    uri
}
