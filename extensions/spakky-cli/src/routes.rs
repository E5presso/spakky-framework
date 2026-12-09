//! `spakky routes`: the entry points of an application, read from its source.
//!
//! An entry point is a method of a controller or handler class that one of the
//! framework's decorators registers: an HTTP route or WebSocket of an
//! `@ApiController`, an rpc of a `@GrpcController`, a command of a
//! `@CliController`, an `@on_event` method of an `@EventHandler`, and a `@task`
//! or `@schedule` method of a `@TaskHandler`. A decorator counts only when its
//! name was imported from the framework package it belongs to.

use std::collections::{BTreeMap, HashMap};
use std::fmt::Write;
use std::path::Path;

use ruff_python_ast::{Decorator, Expr, ExprCall, StmtFunctionDef};
use ruff_text_size::Ranged;
use serde::Serialize;

use crate::envfile::EnvFile;
use crate::failure::Failure;
use crate::live::{LiveHandler, LiveMapping, LiveMappings, same_module, same_name};
use crate::manifest::Manifest;
use crate::places::Place;
use crate::pods::milliseconds;
use crate::run::DEFAULT_ENV_FILE;
use crate::source::{Module, PROJECT_FILE, load};
use crate::symbols::{ClassSymbol, SymbolTable, dotted_name};
use crate::text::Language;

const FASTAPI_PACKAGE: &str = "spakky.plugins.fastapi";
const GRPC_PACKAGE: &str = "spakky.plugins.grpc";
const TYPER_PACKAGE: &str = "spakky.plugins.typer";
const EVENT_PACKAGE: &str = "spakky.event";
const TASK_PACKAGE: &str = "spakky.task";

const HTTP_KIND: &str = "http";
const WEBSOCKET_KIND: &str = "websocket";
const GRPC_KIND: &str = "grpc";
const CLI_KIND: &str = "cli";
const EVENT_KIND: &str = "event";
const TASK_KIND: &str = "task";
const SCHEDULE_KIND: &str = "schedule";

/// The route decorators of `spakky.plugins.fastapi.routes` that fix the HTTP method.
const HTTP_DECORATORS: [&str; 7] = ["get", "post", "put", "patch", "delete", "head", "options"];
/// The route decorators that take the HTTP methods as `methods=`; GET when it is left out.
const METHODS_DECORATORS: [&str; 2] = ["route", "sse"];
const WEBSOCKET_DECORATOR: &str = "websocket";
const DEFAULT_HTTP_METHOD: &str = "GET";
const METHODS_KEYWORD: &str = "methods";
const PATH_KEYWORD: &str = "path";
const PREFIX_KEYWORD: &str = "prefix";
const RPC_DECORATOR: &str = "rpc";
const RPC_TYPE_KEYWORD: &str = "method_type";
const DEFAULT_RPC_TYPE: &str = "UNARY";
const GRPC_PACKAGE_KEYWORD: &str = "package";
const GRPC_SERVICE_KEYWORD: &str = "service_name";
const COMMAND_DECORATOR: &str = "command";
const COMMAND_NAME_KEYWORD: &str = "name";
const GROUP_KEYWORD: &str = "group_name";
const ON_EVENT_DECORATOR: &str = "on_event";
const EVENT_TYPE_KEYWORD: &str = "event_type";
const TASK_DECORATOR: &str = "task";
const SCHEDULE_DECORATOR: &str = "schedule";

/// What stands in a path for a part that is not a string literal in the source.
pub const UNKNOWN: &str = "<dynamic>";
/// How many project classes a decorator or a base class is followed through.
const INHERITANCE_DEPTH: u8 = 8;

const FASTAPI_DISTRIBUTION: &str = "spakky-fastapi";
/// The settings of the HTTP actuator endpoints, as environment variables.
const ACTUATOR_ENABLED: &str = "SPAKKY_FASTAPI_ACTUATOR_ENABLED";
const ACTUATOR_BASE_PATH: &str = "SPAKKY_FASTAPI_ACTUATOR_BASE_PATH";
const DEFAULT_ACTUATOR_BASE_PATH: &str = "/actuator";
/// Each actuator endpoint with the variable that turns it off.
const ACTUATOR_ENDPOINTS: [(&str, &str); 4] = [
    ("health", "SPAKKY_FASTAPI_ACTUATOR_HEALTH_ENABLED"),
    ("readiness", "SPAKKY_FASTAPI_ACTUATOR_READINESS_ENABLED"),
    ("liveness", "SPAKKY_FASTAPI_ACTUATOR_LIVENESS_ENABLED"),
    ("info", "SPAKKY_FASTAPI_ACTUATOR_INFO_ENABLED"),
];
/// Actuator endpoints that are off unless their variable turns them on, with that variable.
const OPT_IN_ACTUATOR_ENDPOINTS: [(&str, &str); 2] = [
    ("pods", "SPAKKY_FASTAPI_ACTUATOR_PODS_ENABLED"),
    ("mappings", "SPAKKY_FASTAPI_ACTUATOR_MAPPINGS_ENABLED"),
];
/// The values a boolean setting reads as false.
const FALSE_VALUES: [&str; 6] = ["0", "false", "f", "no", "n", "off"];
/// The values a boolean setting reads as true.
const TRUE_VALUES: [&str; 6] = ["1", "true", "t", "yes", "y", "on"];

/// One entry point of an application.
#[derive(Debug, Clone, Serialize, PartialEq, Eq)]
pub struct Route {
    /// `http`, `websocket`, `grpc`, `cli`, `event`, `task` or `schedule`.
    pub kind: &'static str,
    /// The HTTP method, or the streaming type of an rpc (`UNARY`); None for the other kinds.
    pub method: Option<String>,
    /// The whole path of an HTTP route or WebSocket (prefix and path joined),
    /// `/<package>.<service>/<method>` of an rpc, `<group> <command>` of a
    /// command, the event type of an event handler; None for tasks.
    pub path: Option<String>,
    /// False when a part of `path` or the method is not a literal in the
    /// source; that part of `path` reads `<dynamic>`.
    pub resolved: bool,
    /// What a schedule is given (`interval=timedelta(minutes=5)`), as written.
    pub detail: Option<String>,
    /// The class that declares the entry point; None for one a plugin adds.
    pub controller: Option<String>,
    /// The method that handles it.
    pub handler: Option<String>,
    /// POSIX path of the file that declares the method, relative to the analyzed root.
    pub file: Option<String>,
    /// 1-based line of the method.
    pub line: Option<u32>,
    /// The distribution that adds the entry point by itself when its plugin is
    /// loaded; None for one the project declares.
    pub provided_by: Option<&'static str>,
    /// 1-based line of the method's first decorator, where a hover on the
    /// route starts; None for one a plugin adds.
    #[serde(skip)]
    pub first_line: Option<u32>,
}

/// What `spakky routes` prints.
#[derive(Debug, Serialize)]
pub struct RoutesReport {
    /// The directory that was analyzed, as it was given.
    pub root: String,
    pub routes: Vec<Route>,
}

/// A decorator argument that has to be a string.
enum Text {
    Known(String),
    /// Written as something other than one string literal.
    Unknown,
}

impl Text {
    fn of(expression: &Expr) -> Self {
        match expression {
            Expr::StringLiteral(literal) => Self::Known(literal.value.to_str().to_owned()),
            _ => Self::Unknown,
        }
    }

    fn is_known(&self) -> bool {
        matches!(self, Self::Known(_))
    }

    fn shown(&self) -> &str {
        match self {
            Self::Known(text) => text,
            Self::Unknown => UNKNOWN,
        }
    }
}

/// What kind of class a decorator makes of the class under it.
enum Controller {
    Api { prefix: Text },
    Grpc { package: Text, service: Text },
    Cli { group: Text },
    EventHandler,
    TaskHandler,
}

/// List the entry points under `root`: the ones the source declares, then the
/// ones the plugins of the project at `root` add by themselves.
pub fn routes(root: &Path) -> Result<RoutesReport, Failure> {
    let modules = load(root, None).map_err(|error| Failure::failed(error.to_string()))?;
    let table = SymbolTable::new(&modules);
    let mut routes = declared(&table);
    if root.join(PROJECT_FILE).is_file() {
        let manifest = Manifest::read(root)?;
        let mut settings: BTreeMap<String, String> =
            match std::fs::read_to_string(root.join(DEFAULT_ENV_FILE)) {
                Ok(text) => EnvFile::values(&text).into_iter().collect(),
                // A project without `.env` runs with the defaults.
                Err(_) => BTreeMap::new(),
            };
        // A variable of the environment wins over the same one in `.env`, as it does under `uv run`.
        settings.extend(std::env::vars());
        let distributions: Vec<String> = manifest.distributions().into_iter().collect();
        routes.extend(provided(&distributions, &settings));
    }
    Ok(RoutesReport {
        root: root.display().to_string(),
        routes,
    })
}

/// The entry points the source declares, ordered by file and line.
pub fn declared(table: &SymbolTable<'_>) -> Vec<Route> {
    let reader = Reader { table };
    let mut routes: Vec<Route> = Vec::new();
    for symbol in &table.classes {
        let module = &table.modules[symbol.module];
        let place = Place {
            path: module.path.clone(),
            line: module.line(symbol.node.name.start()),
        };
        // A test declares the controllers it needs for itself; they are not the application's.
        if place.is_test_code() {
            continue;
        }
        for decorator in &symbol.node.decorator_list {
            if let Some(controller) = reader.controller(symbol, decorator) {
                reader.entry_points(symbol, &controller, &mut routes);
            }
        }
    }
    routes.sort_by(|left, right| {
        (&left.file, left.line, &left.method).cmp(&(&right.file, right.line, &right.method))
    });
    routes
}

/// Markdown between the hovers of two routes of one method, and between paragraphs.
const RULE: &str = "\n\n---\n\n";
const PARAGRAPH: &str = "\n\n";
/// What a hover calls the method of a WebSocket.
const WEBSOCKET_METHOD: &str = "WebSocket";

/// The HTTP routes and WebSockets of a workspace, for the hovers of the language server.
pub struct RouteHovers {
    /// Each route with the dotted name of the module that declares its method.
    routes: Vec<(Route, String)>,
    /// Language of the hovers; English unless set.
    pub language: Language,
}

impl RouteHovers {
    pub fn analyze(table: &SymbolTable<'_>) -> Self {
        let modules: HashMap<&str, &str> = table
            .modules
            .iter()
            .map(|module| (module.path.as_str(), module.name.as_str()))
            .collect();
        let routes = declared(table)
            .into_iter()
            .filter(|route| route.kind == HTTP_KIND || route.kind == WEBSOCKET_KIND)
            .filter_map(|route| {
                let module = (*modules.get(route.file.as_deref()?)?).to_owned();
                Some((route, module))
            })
            .collect();
        Self {
            routes,
            language: Language::default(),
        }
    }

    /// Whether a line of a file holds a route handler: its decorators or its `def` line.
    pub fn holds(&self, path: &str, line: u32) -> bool {
        self.on_line(path, line).next().is_some()
    }

    fn on_line<'s>(
        &'s self,
        path: &'s str,
        line: u32,
    ) -> impl Iterator<Item = &'s (Route, String)> {
        self.routes.iter().filter(move |(route, _)| {
            route.file.as_deref() == Some(path)
                && route
                    .first_line
                    .zip(route.line)
                    .is_some_and(|(first, last)| (first..=last).contains(&line))
        })
    }

    /// Describe the routes a handler at this line serves, as Markdown; with what
    /// the running application reports after each when `live` is given.
    pub fn hover(&self, path: &str, line: u32, live: Option<&LiveMappings>) -> Option<String> {
        let sections: Vec<String> = self
            .on_line(path, line)
            .map(|(route, module)| {
                let mut text = self.described(route);
                if let Some(live) = live {
                    let _ = write!(
                        text,
                        "{PARAGRAPH}{}{PARAGRAPH}{}",
                        self.language.live_heading(),
                        self.live(route, module, live)
                    );
                }
                text
            })
            .collect();
        (!sections.is_empty()).then(|| sections.join(RULE))
    }

    fn described(&self, route: &Route) -> String {
        let method = match route.kind {
            WEBSOCKET_KIND => WEBSOCKET_METHOD.to_owned(),
            _ => route.method.clone().unwrap_or_else(|| UNKNOWN.to_owned()),
        };
        let handler = format!(
            "`{}.{}`",
            route.controller.as_deref().unwrap_or_default(),
            route.handler.as_deref().unwrap_or_default()
        );
        let mut text = self.language.route_heading(
            &method,
            route.path.as_deref().unwrap_or(UNKNOWN),
            &handler,
        );
        if !route.resolved {
            text.push_str(PARAGRAPH);
            text.push_str(self.language.route_unresolved());
        }
        text
    }

    /// Say in Markdown where the running application serves a route and how it has been used.
    fn live(&self, route: &Route, module: &str, live: &LiveMappings) -> String {
        let language = self.language;
        let controller = route.controller.as_deref().unwrap_or_default();
        let handler = route.handler.as_deref().unwrap_or_default();
        let declared = format!("{module}.{controller}.{handler}");
        let of_kind: Vec<&LiveMapping> = live
            .mappings
            .iter()
            .filter(|mapping| mapping.kind == route.kind)
            .collect();
        let exact = |found: &LiveHandler| same_name(&declared, &found.module, &found.qualname);
        // A method a controller inherits is reported under the class that declares it.
        let inherited = |found: &LiveHandler| {
            same_module(module, &found.module) && found.qualname.rsplit('.').next() == Some(handler)
        };
        let mut matched: Vec<&LiveMapping> = of_kind
            .iter()
            .copied()
            .filter(|mapping| mapping.handler.as_ref().is_some_and(exact))
            .collect();
        if matched.is_empty() {
            matched = of_kind
                .iter()
                .copied()
                .filter(|mapping| mapping.handler.as_ref().is_some_and(inherited))
                .collect();
        }
        let wanted = |method: &String| route.method.as_ref().is_none_or(|wanted| wanted == method);
        if route.kind == HTTP_KIND {
            matched.retain(|mapping| mapping.methods.iter().any(wanted));
        }
        if matched.is_empty() {
            return language.live_route_missing();
        }
        let mut text = String::new();
        for (index, mapping) in matched.iter().enumerate() {
            if index > 0 {
                text.push_str(PARAGRAPH);
            }
            if route.kind == WEBSOCKET_KIND {
                text.push_str(&language.live_served_at(WEBSOCKET_METHOD, &mapping.path));
                continue;
            }
            let methods: Vec<&String> = mapping.methods.iter().filter(|m| wanted(m)).collect();
            let shown: Vec<&str> = methods.iter().map(|method| method.as_str()).collect();
            text.push_str(&language.live_served_at(&shown.join(", "), &mapping.path));
            for method in methods {
                let line = match mapping
                    .metrics
                    .iter()
                    .find(|metrics| &metrics.method == method)
                {
                    Some(metrics) => language.live_metrics(
                        method,
                        metrics.requests,
                        metrics.server_errors,
                        &milliseconds(metrics.average_seconds),
                        &milliseconds(metrics.max_seconds),
                    ),
                    None => language.live_no_requests(method),
                };
                // Writing to a String cannot fail.
                let _ = write!(text, "\n- {line}");
            }
        }
        text
    }
}

/// The entry points the framework's plugins add by themselves.
///
/// `spakky-fastapi` serves the actuator endpoints when its plugin and the
/// actuator's are loaded; which of them, and where, is read from `settings`,
/// the environment variables the application starts with.
pub fn provided(distributions: &[String], settings: &BTreeMap<String, String>) -> Vec<Route> {
    let enabled = |variable: &str| {
        settings
            .get(variable)
            .is_none_or(|value| !FALSE_VALUES.contains(&value.trim().to_ascii_lowercase().as_str()))
    };
    let turned_on = |variable: &str| {
        settings
            .get(variable)
            .is_some_and(|value| TRUE_VALUES.contains(&value.trim().to_ascii_lowercase().as_str()))
    };
    if !distributions
        .iter()
        .any(|name| name == FASTAPI_DISTRIBUTION)
        || !enabled(ACTUATOR_ENABLED)
    {
        return Vec::new();
    }
    let base = settings
        .get(ACTUATOR_BASE_PATH)
        .map_or(DEFAULT_ACTUATOR_BASE_PATH, String::as_str)
        .trim_matches('/');
    let base = if base.is_empty() {
        String::new()
    } else {
        format!("/{base}")
    };
    let opted_in = OPT_IN_ACTUATOR_ENDPOINTS
        .iter()
        .filter(|(_, variable)| turned_on(variable));
    ACTUATOR_ENDPOINTS
        .iter()
        .filter(|(_, variable)| enabled(variable))
        .chain(opted_in)
        .map(|(endpoint, _)| Route {
            kind: HTTP_KIND,
            method: Some(DEFAULT_HTTP_METHOD.to_owned()),
            path: Some(format!("{base}/{endpoint}")),
            resolved: true,
            detail: None,
            controller: None,
            handler: None,
            file: None,
            line: None,
            provided_by: Some(FASTAPI_DISTRIBUTION),
            first_line: None,
        })
        .collect()
}

struct Reader<'t, 'a> {
    table: &'t SymbolTable<'a>,
}

impl<'a> Reader<'_, 'a> {
    /// The framework package and name a decorator stands for, if it is one of the framework's.
    ///
    /// A project class that derives from a framework stereotype counts as that stereotype.
    fn framework_name(&self, module: usize, expression: &Expr) -> Option<(&'static str, String)> {
        self.framework_origin(module, expression, INHERITANCE_DEPTH)
    }

    fn framework_origin(
        &self,
        module: usize,
        expression: &Expr,
        depth: u8,
    ) -> Option<(&'static str, String)> {
        let origin = self.table.origin(module, &dotted_name(expression)?);
        let name = origin.rsplit('.').next().unwrap_or(&origin);
        for package in [
            FASTAPI_PACKAGE,
            GRPC_PACKAGE,
            TYPER_PACKAGE,
            EVENT_PACKAGE,
            TASK_PACKAGE,
        ] {
            // The second form is the framework's own source analyzed from above its import root.
            if origin.starts_with(&format!("{package}."))
                || origin.contains(&format!(".{package}."))
            {
                return Some((package, name.to_owned()));
            }
        }
        if depth == 0 {
            return None;
        }
        let symbol = self.table.class(&origin)?;
        symbol
            .bases()
            .iter()
            .find_map(|base| self.framework_origin(symbol.module, base, depth - 1))
    }

    fn controller(&self, symbol: &ClassSymbol<'a>, decorator: &Decorator) -> Option<Controller> {
        let (package, name) = self.framework_name(symbol.module, &decorator.expression)?;
        let call = match &decorator.expression {
            Expr::Call(call) => Some(call),
            _ => None,
        };
        let text = |position: usize, keyword: &str| argument(call, position, keyword).map(Text::of);
        match (package, name.as_str()) {
            (FASTAPI_PACKAGE, "ApiController") => Some(Controller::Api {
                prefix: text(0, PREFIX_KEYWORD).unwrap_or(Text::Unknown),
            }),
            (GRPC_PACKAGE, "GrpcController") => Some(Controller::Grpc {
                package: text(0, GRPC_PACKAGE_KEYWORD).unwrap_or(Text::Unknown),
                // Left out, the service is called what the class is called.
                service: text(1, GRPC_SERVICE_KEYWORD)
                    .unwrap_or_else(|| Text::Known(symbol.name.to_owned())),
            }),
            (TYPER_PACKAGE, "CliController" | "cli_controller") => Some(Controller::Cli {
                group: text(0, GROUP_KEYWORD)
                    .unwrap_or_else(|| Text::Known(pascal_to_kebab(symbol.name))),
            }),
            (EVENT_PACKAGE, "EventHandler" | "event_handler") => Some(Controller::EventHandler),
            (TASK_PACKAGE, "TaskHandler" | "task_handler") => Some(Controller::TaskHandler),
            _ => None,
        }
    }

    /// The methods of the class and of the project classes it derives from;
    /// a method a subclass declares again is listed once, as the subclass has it.
    fn methods(&self, symbol: &ClassSymbol<'a>) -> Vec<(usize, &'a StmtFunctionDef)> {
        let mut found: Vec<(usize, &'a StmtFunctionDef)> = Vec::new();
        self.collect_methods(symbol, INHERITANCE_DEPTH, &mut found);
        found
    }

    fn collect_methods(
        &self,
        symbol: &ClassSymbol<'a>,
        depth: u8,
        found: &mut Vec<(usize, &'a StmtFunctionDef)>,
    ) {
        let mut own: Vec<&'a StmtFunctionDef> = symbol.methods.values().copied().collect();
        own.sort_by_key(|method| method.start());
        for method in own {
            if !found
                .iter()
                .any(|(_, known)| known.name.as_str() == method.name.as_str())
            {
                found.push((symbol.module, method));
            }
        }
        if depth == 0 {
            return;
        }
        for base in symbol.bases() {
            let inherited = self
                .table
                .resolve_expression(symbol.module, base)
                .and_then(|qualname| self.table.class(&qualname));
            if let Some(inherited) = inherited {
                self.collect_methods(inherited, depth - 1, found);
            }
        }
    }

    fn entry_points(
        &self,
        symbol: &ClassSymbol<'a>,
        controller: &Controller,
        routes: &mut Vec<Route>,
    ) {
        for (module_index, method) in self.methods(symbol) {
            let module = &self.table.modules[module_index];
            for decorator in &method.decorator_list {
                let Some((package, name)) =
                    self.framework_name(module_index, &decorator.expression)
                else {
                    continue;
                };
                let call = match &decorator.expression {
                    Expr::Call(call) => Some(call),
                    _ => None,
                };
                let entry = |kind: &'static str,
                             method_name: Option<String>,
                             path: Option<String>,
                             resolved: bool,
                             detail: Option<String>| Route {
                    kind,
                    method: method_name,
                    path,
                    resolved,
                    detail,
                    controller: Some(symbol.name.to_owned()),
                    handler: Some(method.name.as_str().to_owned()),
                    file: Some(module.path.clone()),
                    line: Some(module.line(method.name.start())),
                    provided_by: None,
                    first_line: Some(
                        method
                            .decorator_list
                            .first()
                            .map_or(module.line(method.name.start()), |first| {
                                module.line(first.start())
                            }),
                    ),
                };
                match (controller, package, name.as_str()) {
                    (Controller::Api { prefix }, FASTAPI_PACKAGE, decorator_name) => {
                        let path = argument(call, 0, PATH_KEYWORD).map_or(Text::Unknown, Text::of);
                        let whole = format!("{}{}", prefix.shown(), path.shown());
                        let located = prefix.is_known() && path.is_known();
                        if decorator_name == WEBSOCKET_DECORATOR {
                            routes.push(entry(WEBSOCKET_KIND, None, Some(whole), located, None));
                        } else if HTTP_DECORATORS.contains(&decorator_name) {
                            routes.push(entry(
                                HTTP_KIND,
                                Some(decorator_name.to_ascii_uppercase()),
                                Some(whole),
                                located,
                                None,
                            ));
                        } else if METHODS_DECORATORS.contains(&decorator_name) {
                            match http_methods(call) {
                                Some(methods) => {
                                    for http_method in methods {
                                        routes.push(entry(
                                            HTTP_KIND,
                                            Some(http_method),
                                            Some(whole.clone()),
                                            located,
                                            None,
                                        ));
                                    }
                                }
                                None => {
                                    routes.push(entry(HTTP_KIND, None, Some(whole), false, None))
                                }
                            }
                        }
                    }
                    (Controller::Grpc { package, service }, GRPC_PACKAGE, RPC_DECORATOR) => {
                        let streaming = rpc_type(call);
                        routes.push(entry(
                            GRPC_KIND,
                            streaming.clone(),
                            Some(format!(
                                "/{}.{}/{}",
                                package.shown(),
                                service.shown(),
                                method.name.as_str()
                            )),
                            package.is_known() && service.is_known() && streaming.is_some(),
                            None,
                        ));
                    }
                    (Controller::Cli { group }, TYPER_PACKAGE, COMMAND_DECORATOR) => {
                        // Left out, Typer names the command after the method.
                        let command = argument(call, 0, COMMAND_NAME_KEYWORD).map_or_else(
                            || Text::Known(method.name.as_str().to_lowercase().replace('_', "-")),
                            Text::of,
                        );
                        routes.push(entry(
                            CLI_KIND,
                            None,
                            Some(format!("{} {}", group.shown(), command.shown())),
                            group.is_known() && command.is_known(),
                            None,
                        ));
                    }
                    (Controller::EventHandler, EVENT_PACKAGE, ON_EVENT_DECORATOR) => {
                        let event = argument(call, 0, EVENT_TYPE_KEYWORD)
                            .map(|event| written(module, event));
                        routes.push(entry(
                            EVENT_KIND,
                            None,
                            Some(event.clone().unwrap_or_else(|| UNKNOWN.to_owned())),
                            event.is_some(),
                            None,
                        ));
                    }
                    (Controller::TaskHandler, TASK_PACKAGE, TASK_DECORATOR) => {
                        routes.push(entry(TASK_KIND, None, None, true, None));
                    }
                    (Controller::TaskHandler, TASK_PACKAGE, SCHEDULE_DECORATOR) => {
                        let schedule = call.map(|call| written(module, call)).and_then(|text| {
                            let inside = text.find('(')? + 1;
                            Some(text[inside..text.rfind(')')?].trim().to_owned())
                        });
                        routes.push(entry(SCHEDULE_KIND, None, None, true, schedule));
                    }
                    _ => {}
                }
            }
        }
    }
}

/// The argument of a call given at `position` or as `keyword`.
fn argument<'e>(call: Option<&'e ExprCall>, position: usize, keyword: &str) -> Option<&'e Expr> {
    let call = call?;
    call.arguments
        .keywords
        .iter()
        .find(|given| {
            given
                .arg
                .as_ref()
                .is_some_and(|name| name.as_str() == keyword)
        })
        .map(|given| &given.value)
        .or_else(|| {
            call.arguments
                .args
                .get(position)
                .filter(|given| !matches!(given, Expr::Starred(_)))
        })
}

/// The HTTP methods of `@route` or `@sse`: GET without `methods=`, None when
/// `methods=` is not a list, tuple or set of `HTTPMethod.<NAME>` or strings.
fn http_methods(call: Option<&ExprCall>) -> Option<Vec<String>> {
    let Some(given) = argument(call, usize::MAX, METHODS_KEYWORD) else {
        return Some(vec![DEFAULT_HTTP_METHOD.to_owned()]);
    };
    let elements = match given {
        Expr::List(list) => &list.elts,
        Expr::Set(set) => &set.elts,
        Expr::Tuple(tuple) => &tuple.elts,
        Expr::NoneLiteral(_) => return Some(vec![DEFAULT_HTTP_METHOD.to_owned()]),
        _ => return None,
    };
    let mut methods: Vec<String> = Vec::new();
    for element in elements {
        let method = match element {
            Expr::Attribute(attribute) => attribute.attr.as_str().to_ascii_uppercase(),
            Expr::StringLiteral(literal) => literal.value.to_str().to_ascii_uppercase(),
            _ => return None,
        };
        if !methods.contains(&method) {
            methods.push(method);
        }
    }
    methods.sort();
    (!methods.is_empty()).then_some(methods)
}

/// The streaming type of `@rpc`: `UNARY` without `method_type=`, None when it
/// is not written as `RpcMethodType.<NAME>`.
fn rpc_type(call: Option<&ExprCall>) -> Option<String> {
    match argument(call, 0, RPC_TYPE_KEYWORD) {
        None => Some(DEFAULT_RPC_TYPE.to_owned()),
        Some(Expr::Attribute(attribute)) => Some(attribute.attr.as_str().to_owned()),
        Some(_) => None,
    }
}

/// The source text of a node on one line.
fn written(module: &Module, node: &impl Ranged) -> String {
    module
        .text_of(node.range())
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
}

/// `UserController` as `user-controller`, the way the Typer plugin names a
/// group after its class: a hyphen before every capital but the first.
fn pascal_to_kebab(name: &str) -> String {
    let mut kebab = String::with_capacity(name.len());
    for (index, character) in name.chars().enumerate() {
        if index > 0 && character.is_ascii_uppercase() {
            kebab.push('-');
        }
        kebab.extend(character.to_lowercase());
    }
    kebab
}

impl RoutesReport {
    /// A table: kind, method, path, handler and where it is declared.
    pub fn describe(&self) -> String {
        const HEADER: [&str; 5] = ["KIND", "METHOD", "PATH", "HANDLER", "LOCATION"];
        const EMPTY: &str = "-";
        if self.routes.is_empty() {
            return "No entry points found.\n".to_owned();
        }
        let prefix = if self.root == "." {
            String::new()
        } else {
            format!("{}/", self.root.trim_end_matches(['/', '\\']))
        };
        let rows: Vec<[String; 5]> = self
            .routes
            .iter()
            .map(|route| {
                let path = match (&route.path, &route.detail) {
                    (Some(path), _) => path.clone(),
                    (None, Some(detail)) => detail.clone(),
                    (None, None) => EMPTY.to_owned(),
                };
                let handler = match (&route.controller, &route.handler, route.provided_by) {
                    (Some(controller), Some(handler), _) => format!("{controller}.{handler}"),
                    (_, _, Some(distribution)) => format!("({distribution})"),
                    _ => EMPTY.to_owned(),
                };
                let location = match (&route.file, route.line) {
                    (Some(file), Some(line)) => format!("{prefix}{file}:{line}"),
                    _ => EMPTY.to_owned(),
                };
                [
                    route.kind.to_owned(),
                    route.method.clone().unwrap_or_else(|| EMPTY.to_owned()),
                    path,
                    handler,
                    location,
                ]
            })
            .collect();
        let mut widths = HEADER.map(str::len);
        for row in &rows {
            for (width, cell) in widths.iter_mut().zip(row) {
                *width = (*width).max(cell.chars().count());
            }
        }
        let line = |cells: [&str; 5]| {
            let mut text = String::new();
            for (index, cell) in cells.iter().enumerate() {
                if index + 1 == cells.len() {
                    text += cell;
                } else {
                    text += &format!("{cell:<width$}  ", width = widths[index]);
                }
            }
            text.trim_end().to_owned() + "\n"
        };
        let mut text = line(HEADER);
        for row in &rows {
            text += &line([&row[0], &row[1], &row[2], &row[3], &row[4]]);
        }
        text
    }
}
