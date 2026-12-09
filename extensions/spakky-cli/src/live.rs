//! What a running application reports about itself, read for the hovers of the language server.
//!
//! The editor tells the server where the applications it started listen
//! (`spakky/runningApps`). On a hover the server reads the actuator endpoints
//! `pods` and `mappings` of the application whose folder holds the file. Only
//! loopback addresses are read, each answer is kept for a short time, and an
//! application that does not answer only leaves the hover without its live part.

use std::cell::RefCell;
use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::rc::Rc;
use std::time::{Duration, Instant};

use serde::Deserialize;
use serde::de::DeserializeOwned;

use crate::envfile::EnvFile;
use crate::run::DEFAULT_ENV_FILE;

/// How long one read of an endpoint may take before the hover goes without it.
pub const TIMEOUT: Duration = Duration::from_millis(500);
/// How long an answer, or the failure to get one, is used again.
pub const FRESH_FOR: Duration = Duration::from_secs(2);
/// The largest answer read from an endpoint.
pub const MAX_BYTES: u64 = 4 * 1024 * 1024;
const HTTP_SCHEME: &str = "http://";
/// Hosts an address may name: the machine the editor runs on.
const LOOPBACK_HOSTS: [&str; 3] = ["127.0.0.1", "[::1]", "localhost"];
/// The setting that moves the actuator endpoints, as `spakky-fastapi` reads it.
const BASE_PATH_VARIABLE: &str = "SPAKKY_FASTAPI_ACTUATOR_BASE_PATH";
const DEFAULT_BASE_PATH: &str = "/actuator";
const PODS_ENDPOINT: &str = "pods";
const MAPPINGS_ENDPOINT: &str = "mappings";

/// What `GET {base_path}/pods` answers.
#[derive(Debug, Clone, Deserialize)]
pub struct LivePods {
    pub pods: Vec<LivePod>,
}

/// One pod of the running container.
#[derive(Debug, Clone, Deserialize)]
pub struct LivePod {
    pub name: String,
    pub module: String,
    pub qualname: String,
    pub scope: String,
    pub instantiated: bool,
    /// Seconds the latest instantiation took; None while not instantiated.
    pub elapsed_seconds: Option<f64>,
    pub instantiation_count: u64,
    pub dependencies: Vec<LiveDependency>,
}

/// The pods one constructor parameter received.
#[derive(Debug, Clone, Deserialize)]
pub struct LiveDependency {
    pub parameter: String,
    pub pods: Vec<String>,
}

/// What `GET {base_path}/mappings` answers.
#[derive(Debug, Clone, Deserialize)]
pub struct LiveMappings {
    pub mappings: Vec<LiveMapping>,
}

/// One route registered in the running application.
#[derive(Debug, Clone, Deserialize)]
pub struct LiveMapping {
    /// `http` or `websocket`.
    pub kind: String,
    pub path: String,
    pub methods: Vec<String>,
    /// The function that handles the route; None when it is not a function.
    pub handler: Option<LiveHandler>,
    pub metrics: Vec<LiveMetrics>,
}

/// Where the function that handles a route is declared.
#[derive(Debug, Clone, Deserialize)]
pub struct LiveHandler {
    pub module: String,
    pub qualname: String,
}

/// What one method of a route has served since the application started.
#[derive(Debug, Clone, Deserialize)]
pub struct LiveMetrics {
    pub method: String,
    pub requests: u64,
    /// Responses with a 5xx status.
    pub server_errors: u64,
    pub average_seconds: f64,
    pub max_seconds: f64,
}

/// Whether a module name read from the source names the module a running application reports.
///
/// The source names a module from the analyzed folder (`src.shop.orders`);
/// the application from where it is imported (`shop.orders`).
pub fn same_module(read: &str, reported: &str) -> bool {
    read == reported
        || read
            .strip_suffix(reported)
            .is_some_and(|prefix| prefix.ends_with('.'))
}

/// Whether a qualified name read from the source names the class or function a running
/// application reports by its module and qualified name.
pub fn same_name(identifier: &str, module: &str, qualname: &str) -> bool {
    same_module(identifier, &format!("{module}.{qualname}"))
}

impl LivePods {
    /// The pod declared by the class or function with this qualified name.
    pub fn declared_by(&self, identifier: &str) -> Option<&LivePod> {
        self.pods
            .iter()
            .find(|pod| same_name(identifier, &pod.module, &pod.qualname))
    }

    pub fn named(&self, name: &str) -> Option<&LivePod> {
        self.pods.iter().find(|pod| pod.name == name)
    }
}

/// An application the editor started, and where its actuator endpoints are.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RunningApp {
    /// Folder of the project, with symbolic links resolved.
    pub folder: PathBuf,
    /// `http://127.0.0.1:8000/actuator`, without a slash at the end.
    pub actuator: String,
}

/// Return `http://host:port` of a URL whose host is a loopback address; None for any other URL.
///
/// The URL may end with a slash and nothing else: it names an application, not a page.
pub fn loopback_origin(url: &str) -> Option<String> {
    let rest = url.strip_prefix(HTTP_SCHEME)?;
    let authority = rest.strip_suffix('/').unwrap_or(rest);
    if authority.contains(['/', '@', '?', '#']) {
        return None;
    }
    let (host, port) = match authority.rsplit_once(':') {
        Some((host, port)) if !host.is_empty() && !port.contains(']') => (host, Some(port)),
        _ => (authority, None),
    };
    if !LOOPBACK_HOSTS.contains(&host.to_ascii_lowercase().as_str()) {
        return None;
    }
    match port {
        Some(port) if port.parse::<u16>().is_err() => None,
        Some(port) => Some(format!("{HTTP_SCHEME}{host}:{port}")),
        None => Some(format!("{HTTP_SCHEME}{host}")),
    }
}

type Cache<T> = RefCell<HashMap<String, (Instant, Option<Rc<T>>)>>;

/// The applications the editor runs and what they last answered.
pub struct Live {
    apps: Vec<RunningApp>,
    agent: ureq::Agent,
    pods: Cache<LivePods>,
    mappings: Cache<LiveMappings>,
}

impl Default for Live {
    fn default() -> Self {
        let agent: ureq::Agent = ureq::Agent::config_builder()
            .timeout_global(Some(TIMEOUT))
            // The address is on this machine: no proxy, and no redirect away from it.
            .proxy(None)
            .max_redirects(0)
            .build()
            .into();
        Self {
            apps: Vec::new(),
            agent,
            pods: RefCell::new(HashMap::new()),
            mappings: RefCell::new(HashMap::new()),
        }
    }
}

impl Live {
    /// Replace the running applications with these `(folder, url)` pairs.
    ///
    /// A URL that is not a loopback address is left out. The actuator path is
    /// read from the folder's `.env`, the file `spakky run` starts with.
    pub fn set_apps(&mut self, apps: Vec<(PathBuf, String)>) {
        self.apps = apps
            .into_iter()
            .filter_map(|(folder, url)| {
                let origin = loopback_origin(&url)?;
                let base = Self::base_path(&folder);
                Some(RunningApp {
                    folder: folder.canonicalize().unwrap_or(folder),
                    actuator: format!("{origin}{base}"),
                })
            })
            .collect();
        self.pods.borrow_mut().clear();
        self.mappings.borrow_mut().clear();
    }

    pub fn apps(&self) -> &[RunningApp] {
        &self.apps
    }

    /// The application whose folder holds a file; the innermost when folders nest.
    pub fn app_for(&self, file: &Path) -> Option<&RunningApp> {
        self.apps
            .iter()
            .filter(|app| file.starts_with(&app.folder))
            .max_by_key(|app| app.folder.components().count())
    }

    /// The pods of a running application; None when it does not answer with them.
    pub fn pods(&self, app: &RunningApp) -> Option<Rc<LivePods>> {
        self.read(&self.pods, &format!("{}/{PODS_ENDPOINT}", app.actuator))
    }

    /// The routes of a running application; None when it does not answer with them.
    pub fn mappings(&self, app: &RunningApp) -> Option<Rc<LiveMappings>> {
        self.read(
            &self.mappings,
            &format!("{}/{MAPPINGS_ENDPOINT}", app.actuator),
        )
    }

    fn read<T: DeserializeOwned>(&self, cache: &Cache<T>, url: &str) -> Option<Rc<T>> {
        if let Some((at, value)) = cache.borrow().get(url)
            && at.elapsed() < FRESH_FOR
        {
            return value.clone();
        }
        let value = self.fetch(url).map(Rc::new);
        cache
            .borrow_mut()
            .insert(url.to_owned(), (Instant::now(), value.clone()));
        value
    }

    fn fetch<T: DeserializeOwned>(&self, url: &str) -> Option<T> {
        // A closed port, a 404 of an endpoint left off, or an answer too large
        // all leave the hover as the source alone describes it.
        let mut response = self.agent.get(url).call().ok()?;
        let text = response
            .body_mut()
            .with_config()
            .limit(MAX_BYTES)
            .read_to_string()
            .ok()?;
        serde_json::from_str(&text).ok()
    }

    /// The actuator path of a project, as `spakky-fastapi` normalizes it.
    fn base_path(folder: &Path) -> String {
        let configured = std::fs::read_to_string(folder.join(DEFAULT_ENV_FILE))
            .ok()
            .and_then(|text| {
                EnvFile::values(&text)
                    .into_iter()
                    .find(|(name, _)| name == BASE_PATH_VARIABLE)
                    .map(|(_, value)| value)
            });
        let path = configured.as_deref().unwrap_or(DEFAULT_BASE_PATH);
        let path = path.trim().trim_matches('/');
        if path.is_empty() {
            String::new()
        } else {
            format!("/{path}")
        }
    }
}
