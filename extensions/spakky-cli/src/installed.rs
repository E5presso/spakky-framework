//! The plugins installed in the environment of a project.
//!
//! The framework finds a plugin by its `spakky.plugins` entry point, and so
//! does this module: it reads the `entry_points.txt` of every `*.dist-info`
//! in the environment's `site-packages`. Python is not started. A plugin
//! describes itself in a `spakky-plugin.toml` next to the module its entry
//! point names; one without that file is described by the name and summary of
//! its `METADATA`.

use std::fs;
use std::path::{Path, PathBuf};

use serde::Deserialize;

use crate::catalog::{EnvironmentVariable, OTHER_CATEGORY, Package, Publisher, Source};
use crate::listing::Listing;
use crate::localized::{Lines, Text};
use crate::manifest::Manifest;
use crate::settings::Settings;
use crate::uv::Uv;

/// File a package describes itself in.
pub const METADATA_FILE: &str = "spakky-plugin.toml";
/// Entry point group the framework loads plugins from.
pub const ENTRY_POINT_GROUP: &str = "spakky.plugins";
const SCHEMA_VERSION: u64 = 1;
const DIST_INFO_SUFFIX: &str = ".dist-info";
const ENTRY_POINTS_FILE: &str = "entry_points.txt";
const CORE_METADATA_FILE: &str = "METADATA";
const PATH_FILE_EXTENSION: &str = "pth";
const SITE_PACKAGES: &str = "site-packages";
const POSIX_LIBRARY: &str = "lib";
const WINDOWS_LIBRARY: &str = "Lib";
const PYTHON_DIRECTORY_PREFIX: &str = "python";
const NAME_HEADER: &str = "name:";
const VERSION_HEADER: &str = "version:";
const SUMMARY_HEADER: &str = "summary:";
/// The largest file of a distribution that is read.
const MAX_BYTES: u64 = 1024 * 1024;

/// `spakky-plugin.toml`.
#[derive(Deserialize)]
struct Described {
    schema: u64,
    #[serde(default)]
    category: Option<String>,
    description: Text,
    #[serde(default)]
    needs_service: Option<String>,
    #[serde(default)]
    core: Vec<String>,
    #[serde(default)]
    dependencies: Vec<String>,
    #[serde(default)]
    env: Vec<Example>,
    #[serde(default)]
    env_note: Option<Lines>,
}

#[derive(Deserialize)]
struct Example {
    name: String,
    example: String,
    #[serde(default)]
    set: bool,
}

/// The plugins installed in the environment of `project`, by distribution name.
///
/// A project without an environment has none.
pub fn plugins(project: &Path) -> Vec<Package> {
    let Some(environment) = Uv::environment(project) else {
        return Vec::new();
    };
    let mut found: Vec<Package> = site_packages(&environment)
        .iter()
        .flat_map(|site| plugins_of(site))
        .collect();
    found.sort_by(|left, right| left.package.cmp(&right.package));
    found
}

/// The `site-packages` directories of an environment.
fn site_packages(environment: &Path) -> Vec<PathBuf> {
    let mut sites = vec![environment.join(WINDOWS_LIBRARY).join(SITE_PACKAGES)];
    sites.extend(
        entries(&environment.join(POSIX_LIBRARY))
            .into_iter()
            .filter(|path| {
                path.file_name()
                    .and_then(|name| name.to_str())
                    .is_some_and(|name| name.starts_with(PYTHON_DIRECTORY_PREFIX))
            })
            .map(|path| path.join(SITE_PACKAGES)),
    );
    sites.retain(|site| site.is_dir());
    sites.dedup();
    sites
}

fn entries(directory: &Path) -> Vec<PathBuf> {
    let mut paths: Vec<PathBuf> = fs::read_dir(directory)
        .into_iter()
        .flatten()
        .flatten()
        .map(|entry| entry.path())
        .collect();
    paths.sort();
    paths
}

fn plugins_of(site: &Path) -> Vec<Package> {
    let roots = import_roots(site);
    entries(site)
        .into_iter()
        .filter(|path| {
            path.file_name()
                .and_then(|name| name.to_str())
                .is_some_and(|name| name.ends_with(DIST_INFO_SUFFIX))
        })
        .filter_map(|distribution| plugin(&distribution, &roots))
        .collect()
}

/// Where modules are imported from: `site-packages` and the directories its
/// `*.pth` files add, which is how an editable install points at its sources.
fn import_roots(site: &Path) -> Vec<PathBuf> {
    let mut roots = vec![site.to_path_buf()];
    for path in entries(site) {
        if path
            .extension()
            .is_none_or(|extension| extension != PATH_FILE_EXTENSION)
        {
            continue;
        }
        let Some(text) = read(&path) else { continue };
        roots.extend(
            text.lines()
                .map(str::trim)
                .map(Path::new)
                .filter(|line| line.is_absolute() && line.is_dir())
                .map(Path::to_path_buf),
        );
    }
    roots
}

/// The package of one `*.dist-info`, or None when it has no plugin entry point.
fn plugin(distribution: &Path, roots: &[PathBuf]) -> Option<Package> {
    let modules = entry_point_modules(&read(&distribution.join(ENTRY_POINTS_FILE))?);
    if modules.is_empty() {
        return None;
    }
    let metadata = read(&distribution.join(CORE_METADATA_FILE))?;
    let header = |wanted: &str| {
        metadata
            .lines()
            .take_while(|line| !line.trim().is_empty())
            .find_map(|line| {
                let (name, value) = line.split_at_checked(wanted.len())?;
                name.eq_ignore_ascii_case(wanted).then(|| value.trim())
            })
            .filter(|value| !value.is_empty())
    };
    let name = Manifest::normalized(header(NAME_HEADER)?);
    let version = header(VERSION_HEADER).map(str::to_owned);
    let described = modules
        .iter()
        .flat_map(|module| {
            let relative: PathBuf = module
                .rsplit_once('.')
                .map_or_else(PathBuf::new, |parent| parent.0.split('.').collect());
            roots
                .iter()
                .map(move |root| root.join(&relative).join(METADATA_FILE))
        })
        .find(|path| path.is_file())
        .and_then(|path| self_described(&name, &path));
    let package = described.unwrap_or_else(|| Package {
        name: Package::short_name(&name),
        package: name.clone(),
        publisher: Publisher::Community,
        source: Source::Installed,
        description: Text::english(header(SUMMARY_HEADER).unwrap_or(&name)),
        category: OTHER_CATEGORY.to_owned(),
        core: Vec::new(),
        dependencies: Vec::new(),
        needs_service: None,
        version: None,
        env: Vec::new(),
        env_note: None,
    });
    Listing::checked(Package { version, ..package }, Source::Installed)
}

/// The package a metadata file describes, with `required` of each variable
/// read off the settings classes beside the file. None when the file cannot be used.
fn self_described(name: &str, path: &Path) -> Option<Package> {
    let described: Described = toml::from_str(&read(path)?).ok()?;
    if described.schema != SCHEMA_VERSION {
        return None;
    }
    let settings = Settings::read(path.parent()?);
    let package = Package {
        name: Package::short_name(name),
        package: name.to_owned(),
        publisher: Publisher::Community,
        source: Source::Installed,
        description: described.description,
        category: described
            .category
            .unwrap_or_else(|| OTHER_CATEGORY.to_owned()),
        core: described.core,
        dependencies: described.dependencies,
        needs_service: described.needs_service,
        version: None,
        env: described
            .env
            .into_iter()
            .map(|variable| EnvironmentVariable {
                required: settings
                    .variables
                    .get(&variable.name)
                    .copied()
                    .unwrap_or(false),
                name: variable.name,
                example: variable.example,
                set: variable.set,
            })
            .collect(),
        env_note: described.env_note,
    };
    Listing::checked(package, Source::Installed)
}

/// The modules the `spakky.plugins` entry points of an `entry_points.txt` name.
pub fn entry_point_modules(entry_points: &str) -> Vec<String> {
    let mut modules = Vec::new();
    let mut inside = false;
    for line in entry_points.lines().map(str::trim) {
        if let Some(section) = line.strip_prefix('[').and_then(|l| l.strip_suffix(']')) {
            inside = section.trim() == ENTRY_POINT_GROUP;
            continue;
        }
        if !inside || line.starts_with(['#', ';']) {
            continue;
        }
        let Some((_, target)) = line.split_once('=') else {
            continue;
        };
        let module = target.split([':', '[']).next().unwrap_or_default().trim();
        let identifier = |part: &str| {
            !part.is_empty()
                && !part.starts_with(|c: char| c.is_ascii_digit())
                && part.chars().all(|c| c.is_alphanumeric() || c == '_')
        };
        if module.split('.').all(identifier) {
            modules.push(module.to_owned());
        }
    }
    modules
}

/// The text of a file of a distribution; None when it is missing, too large or not UTF-8.
fn read(path: &Path) -> Option<String> {
    if fs::metadata(path).ok()?.len() > MAX_BYTES {
        return None;
    }
    fs::read_to_string(path).ok()
}
