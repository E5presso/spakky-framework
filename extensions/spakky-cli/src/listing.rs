//! The list of packages the catalog is filled from.
//!
//! Three lists have the same form. The one compiled in (`plugins.json`) is
//! built from the packages of the repository and is always there. The one
//! published online also holds the Spakky plugins found on PyPI, so a plugin
//! shows up without a new command line. The third is the copy of the online
//! list in the user's cache directory. A command that may use the network
//! takes the cached copy while it is fresh, downloads the list otherwise, and
//! falls back to an old copy and then to the compiled-in list, without failing.
//!
//! Whatever comes from outside the executable is data: every entry is checked
//! before its names can reach a `uv` command line, `pyproject.toml` or
//! `.env.example`, and an entry that does not pass is left out.

use std::fs;
use std::path::{Path, PathBuf};
use std::time::{Duration, SystemTime};

use serde::{Deserialize, Serialize};

use crate::catalog::{CORE_CATEGORY, OTHER_CATEGORY, Package, Publisher, Source};
use crate::failure::Failure;

const BUILT_IN: &str = include_str!("../plugins.json");
/// The version of the list this command line reads; a list of another version is not used.
pub const SCHEMA_VERSION: u64 = 1;
/// Where the online list is published.
pub const DEFAULT_URL: &str = "https://framework.spakky.com/catalog/v1/plugins.json";
/// Environment variable that names another URL (`https://`, `http://` or `file://`) for the online list.
pub const URL_ENVIRONMENT: &str = "SPAKKY_CATALOG_URL";
/// Environment variable that keeps the command line off the network, like `--offline`.
pub const OFFLINE_ENVIRONMENT: &str = "SPAKKY_OFFLINE";
/// Environment variable that names the directory the downloaded list is kept in.
pub const CACHE_ENVIRONMENT: &str = "SPAKKY_CACHE_DIR";
/// How long a downloaded list is used before it is downloaded again.
pub const CACHE_LIFETIME: Duration = Duration::from_secs(24 * 60 * 60);
/// How long after a failed download the next one is tried.
pub const RETRY_AFTER: Duration = Duration::from_secs(10 * 60);
/// The longest a download may take, connecting included.
const TIMEOUT: Duration = Duration::from_secs(3);
/// The largest list that is read.
const MAX_BYTES: u64 = 2 * 1024 * 1024;
const FILE_SCHEME: &str = "file://";
const WEB_SCHEMES: [&str; 2] = ["https://", "http://"];
const CACHE_DIRECTORY: &str = "spakky";
const LIST_DIRECTORY: &str = "catalog";
const LIST_EXTENSION: &str = "json";
const FAILED_EXTENSION: &str = "failed";
const FILE_NAME_LENGTH: usize = 120;
const FALSE_VALUES: [&str; 4] = ["", "0", "false", "no"];
const USER_AGENT: &str = concat!("spakky-cli/", env!("CARGO_PKG_VERSION"));

/// Whether a command may download the list.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Reach {
    /// Download the list when the cached copy is missing or old.
    Fetch,
    /// Use the cached copy whatever its age, and never the network.
    Cached,
}

/// Which list the packages of a catalog came from.
#[derive(Debug, Clone, Copy, Serialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum ListSource {
    /// Downloaded by this run.
    Online,
    /// The copy of the online list in the cache directory.
    Cache,
    /// The list compiled into the executable.
    Builtin,
}

/// What `--json` says about the list a catalog was read from.
#[derive(Debug, Clone, Serialize, PartialEq, Eq)]
pub struct ListInfo {
    pub source: ListSource,
    /// Where the online list is; None when the command line is told to stay offline with no cache.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub url: Option<String>,
    /// Why the online list was not used, when this run tried to download it.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub problem: Option<String>,
}

/// Where the lists are and whether the network may be used.
#[derive(Debug, Clone)]
pub struct Listing {
    url: String,
    offline: bool,
    /// The cache directory; None to neither read nor write a cached list.
    cache: Option<PathBuf>,
}

/// A list as it is written to JSON.
#[derive(Deserialize)]
struct Document {
    schema: u64,
    packages: Vec<serde_json::Value>,
}

impl Listing {
    /// Only the compiled-in list.
    pub fn built_in() -> Self {
        Self {
            url: DEFAULT_URL.to_owned(),
            offline: true,
            cache: None,
        }
    }

    /// The lists as the environment configures them; `offline` is the `--offline` flag.
    pub fn from_environment(offline: bool) -> Self {
        let variable = |name: &str| std::env::var(name).ok().filter(|value| !value.is_empty());
        let told_offline = variable(OFFLINE_ENVIRONMENT)
            .is_some_and(|value| !FALSE_VALUES.contains(&value.to_ascii_lowercase().as_str()));
        Self {
            url: variable(URL_ENVIRONMENT).unwrap_or_else(|| DEFAULT_URL.to_owned()),
            offline: offline || told_offline,
            cache: variable(CACHE_ENVIRONMENT)
                .map(PathBuf::from)
                .or_else(Self::user_cache),
        }
    }

    /// The lists at `url`, cached in `cache`.
    pub fn at(url: impl Into<String>, cache: Option<PathBuf>, offline: bool) -> Self {
        Self {
            url: url.into(),
            offline,
            cache,
        }
    }

    /// The directory of this command line in the user's cache directory.
    fn user_cache() -> Option<PathBuf> {
        let variable = |name: &str| {
            std::env::var_os(name)
                .filter(|value| !value.is_empty())
                .map(PathBuf::from)
        };
        if cfg!(target_os = "macos") {
            variable("HOME").map(|home| home.join("Library/Caches").join(CACHE_DIRECTORY))
        } else if cfg!(windows) {
            variable("LOCALAPPDATA").map(|data| data.join(CACHE_DIRECTORY).join("cache"))
        } else {
            variable("XDG_CACHE_HOME")
                .or_else(|| variable("HOME").map(|home| home.join(".cache")))
                .map(|cache| cache.join(CACHE_DIRECTORY))
        }
    }

    /// The packages of the best list at hand, and which list that was.
    ///
    /// The packages of the compiled-in list that the other list lacks are
    /// added, so a package this command line knows is never missing.
    pub fn packages(&self, reach: Reach) -> Result<(Vec<Package>, ListInfo), Failure> {
        let built_in = Self::parse(BUILT_IN, Source::Builtin)
            .map_err(|problem| Failure::failed(format!("the built-in plugin list is {problem}")))?;
        let (found, source, problem) = self.online(reach);
        let info = ListInfo {
            source,
            url: (source != ListSource::Builtin || problem.is_some()).then(|| self.url.clone()),
            problem,
        };
        let mut packages = found.unwrap_or_default();
        for package in built_in {
            if !packages
                .iter()
                .any(|known| known.package == package.package)
            {
                packages.push(package);
            }
        }
        Ok((packages, info))
    }

    /// The online list or its cached copy, where it came from, and what went wrong downloading it.
    fn online(&self, reach: Reach) -> (Option<Vec<Package>>, ListSource, Option<String>) {
        if let Some(path) = self.url.strip_prefix(FILE_SCHEME) {
            if self.offline {
                return (None, ListSource::Builtin, None);
            }
            return match Self::read_limited(Path::new(path))
                .and_then(|text| Self::parse(&text, Source::Online))
            {
                Ok(packages) => (Some(packages), ListSource::Online, None),
                Err(problem) => (None, ListSource::Builtin, Some(problem)),
            };
        }
        let cached = self.cache_file(LIST_EXTENSION);
        let read_cache = || {
            let text = Self::read_limited(cached.as_deref()?).ok()?;
            Self::parse(&text, Source::Online).ok()
        };
        let fresh = |path: &Option<PathBuf>, lifetime: Duration| {
            path.as_deref()
                .and_then(|path| fs::metadata(path).ok()?.modified().ok())
                .and_then(|written| SystemTime::now().duration_since(written).ok())
                .is_some_and(|age| age < lifetime)
        };
        let mut problem = None;
        if reach == Reach::Fetch && !self.offline {
            if fresh(&cached, CACHE_LIFETIME)
                && let Some(packages) = read_cache()
            {
                return (Some(packages), ListSource::Cache, None);
            }
            let failed = self.cache_file(FAILED_EXTENSION);
            if !fresh(&failed, RETRY_AFTER) {
                let downloaded = self.download().and_then(|text| {
                    Self::parse(&text, Source::Online).map(|packages| (text, packages))
                });
                match downloaded {
                    Ok((text, packages)) => {
                        Self::remember(cached.as_deref(), &text);
                        if let Some(failed) = &failed {
                            // A marker that is not there needs no removal.
                            let _ = fs::remove_file(failed);
                        }
                        return (Some(packages), ListSource::Online, None);
                    }
                    Err(reason) => {
                        Self::remember(failed.as_deref(), &reason);
                        problem = Some(reason);
                    }
                }
            }
        }
        match read_cache() {
            Some(packages) => (Some(packages), ListSource::Cache, problem),
            None => (None, ListSource::Builtin, problem),
        }
    }

    /// The file of this URL's list in the cache directory, with `extension`.
    fn cache_file(&self, extension: &str) -> Option<PathBuf> {
        let name: String = self
            .url
            .chars()
            .map(|c| if c.is_ascii_alphanumeric() { c } else { '_' })
            .take(FILE_NAME_LENGTH)
            .collect();
        Some(
            self.cache
                .as_ref()?
                .join(LIST_DIRECTORY)
                .join(format!("{name}.{extension}")),
        )
    }

    /// Write `text` to a cache file. A cache that cannot be written is not
    /// an error: the next run downloads the list again.
    fn remember(path: Option<&Path>, text: &str) {
        if let Some(path) = path
            && let Some(directory) = path.parent()
            && fs::create_dir_all(directory).is_ok()
        {
            let _ = fs::write(path, text);
        }
    }

    fn read_limited(path: &Path) -> Result<String, String> {
        let size = fs::metadata(path)
            .map_err(|error| format!("unreadable: {error}"))?
            .len();
        if size > MAX_BYTES {
            return Err(format!("larger than {MAX_BYTES} bytes"));
        }
        fs::read_to_string(path).map_err(|error| format!("unreadable: {error}"))
    }

    fn download(&self) -> Result<String, String> {
        if !WEB_SCHEMES
            .iter()
            .any(|scheme| self.url.starts_with(scheme))
        {
            return Err(format!(
                "not an https://, http:// or file:// URL: {}",
                self.url
            ));
        }
        // `ring` builds for every release target with a C compiler alone, which
        // the provider rustls prefers does not; rustls marks it deprecated for
        // lacking post-quantum key exchange, which a public list does not need.
        // Installed once for the process; a second call finds it installed.
        #[allow(deprecated)]
        let provider = rustls::crypto::ring::default_provider();
        let _ = provider.install_default();
        let agent: ureq::Agent = ureq::Agent::config_builder()
            .timeout_global(Some(TIMEOUT))
            .user_agent(USER_AGENT)
            .build()
            .into();
        let mut response = agent
            .get(&self.url)
            .call()
            .map_err(|error| format!("unreachable: {error}"))?;
        response
            .body_mut()
            .with_config()
            .limit(MAX_BYTES)
            .read_to_string()
            .map_err(|error| format!("unreadable: {error}"))
    }

    /// The usable packages of a list. An entry that is not a package, or
    /// that fails a check, is left out; a list of another schema is refused.
    pub fn parse(text: &str, source: Source) -> Result<Vec<Package>, String> {
        let document: Document =
            serde_json::from_str(text).map_err(|error| format!("not a plugin list: {error}"))?;
        if document.schema != SCHEMA_VERSION {
            return Err(format!(
                "of schema {}, and this command line reads schema {SCHEMA_VERSION}",
                document.schema
            ));
        }
        Ok(document
            .packages
            .into_iter()
            .filter_map(|entry| serde_json::from_value::<Package>(entry).ok())
            .filter_map(|package| Self::checked(package, source))
            .collect())
    }

    /// `package` as the catalog holds it, or None when a value of it could
    /// not be used safely as a command argument, a dependency or a line of `.env.example`.
    pub fn checked(mut package: Package, source: Source) -> Option<Package> {
        let texts = package.description.all().all(Self::is_line)
            && !package.description.en.trim().is_empty()
            && package
                .env_note
                .as_ref()
                .is_none_or(|note| note.all().all(Self::is_line));
        let variables = package
            .env
            .iter()
            .all(|variable| Self::is_variable(&variable.name) && Self::is_line(&variable.example));
        let usable = Self::is_distribution(&package.package)
            && Self::is_token(&package.category)
            && package.core.iter().all(|core| Self::is_distribution(core))
            && package
                .dependencies
                .iter()
                .all(|name| Self::is_requirement(name))
            && package.needs_service.as_deref().is_none_or(Self::is_token)
            && package.version.as_deref().is_none_or(Self::is_line)
            && texts
            && variables;
        if !usable {
            return None;
        }
        package.name = Package::short_name(&package.package);
        package.source = source;
        if package.is_community() && package.category == CORE_CATEGORY {
            package.category = OTHER_CATEGORY.to_owned();
        }
        if source == Source::Installed {
            package.publisher = Publisher::Community;
        }
        Some(package)
    }

    /// A normalized distribution name: `spakky-fastapi`.
    pub fn is_distribution(name: &str) -> bool {
        Self::is_name(name, |c| c.is_ascii_lowercase() || c.is_ascii_digit())
    }

    fn is_name(name: &str, edge: impl Fn(char) -> bool) -> bool {
        let inner = |c: char| edge(c) || "._-".contains(c);
        name.chars().next().is_some_and(&edge)
            && name.chars().last().is_some_and(&edge)
            && name.chars().all(inner)
    }

    /// A distribution name with optional extras, and nothing else: no
    /// version, no URL, no option (`psycopg[binary]`).
    fn is_requirement(text: &str) -> bool {
        let (name, extras) = match text.strip_suffix(']').and_then(|rest| rest.split_once('[')) {
            Some((name, extras)) => (name, Some(extras)),
            None => (text, None),
        };
        let word = |text: &str| Self::is_name(text, |c| c.is_ascii_alphanumeric());
        word(name) && extras.is_none_or(|extras| extras.split(',').all(word))
    }

    /// A lowercase name of letters, digits and `-` (`messaging`).
    fn is_token(text: &str) -> bool {
        let edge = |c: char| c.is_ascii_lowercase() || c.is_ascii_digit();
        text.chars().next().is_some_and(edge)
            && text.chars().last().is_some_and(edge)
            && text.chars().all(|c| edge(c) || c == '-')
    }

    fn is_variable(name: &str) -> bool {
        name.chars()
            .next()
            .is_some_and(|c| c.is_ascii_alphabetic() || c == '_')
            && name.chars().all(|c| c.is_ascii_alphanumeric() || c == '_')
    }

    /// Text without line breaks or other control characters.
    fn is_line(text: &str) -> bool {
        !text.chars().any(char::is_control)
    }
}
