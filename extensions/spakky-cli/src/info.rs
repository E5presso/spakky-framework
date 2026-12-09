//! `spakky info`: the tools at hand and what the project is made of.

use std::fs;
use std::path::Path;

use serde::Serialize;

use crate::catalog::{Catalog, DISTRIBUTION_PREFIX, FRAMEWORK, Publisher};
use crate::failure::Failure;
use crate::manifest::Manifest;
use crate::run::absolute;
use crate::source::PROJECT_FILE;
use crate::uv::Uv;

const PYTHON_VERSION_FILE: &str = ".python-version";
const LOCK_FILE: &str = "uv.lock";
/// The distribution of this command line.
const COMMAND_LINE: &str = "spakky-cli";
const FRAMEWORK_ROLE: &str = "framework";
const CORE_ROLE: &str = "core";
const PLUGIN_ROLE: &str = "plugin";
const TOOL_ROLE: &str = "tool";
const OTHER_ROLE: &str = "other";

/// What `spakky info` reports.
#[derive(Debug, Serialize)]
pub struct InfoReport {
    pub cli: CliInfo,
    pub uv: UvInfo,
    /// None when the directory holds no `pyproject.toml`.
    pub project: Option<ProjectInfo>,
}

#[derive(Debug, Serialize)]
pub struct CliInfo {
    pub version: &'static str,
}

#[derive(Debug, Serialize)]
pub struct UvInfo {
    /// The name `uv` is started by: `uv`, or `$SPAKKY_UV`.
    pub program: String,
    /// None when `uv` cannot be started.
    pub version: Option<String>,
}

#[derive(Debug, Serialize)]
pub struct ProjectInfo {
    pub name: Option<String>,
    pub version: Option<String>,
    pub directory: String,
    /// `[tool.spakky] package`.
    pub package: Option<String>,
    pub run: RunInfo,
    pub python: PythonInfo,
    /// Where `packages` were read from: `uv.lock`, or `pyproject.toml` when there is no lock.
    pub packages_from: &'static str,
    /// The framework's distributions the project has.
    pub packages: Vec<PackageInfo>,
    /// Short names of the plugins among `packages`.
    pub plugins: Vec<String>,
}

/// `[tool.spakky.run]`.
#[derive(Debug, Serialize)]
pub struct RunInfo {
    pub kind: Option<String>,
    pub target: Option<String>,
}

#[derive(Debug, Serialize)]
pub struct PythonInfo {
    /// The version `.python-version` pins.
    pub pinned: Option<String>,
    /// `[project] requires-python`.
    pub requires: Option<String>,
}

#[derive(Debug, Serialize)]
pub struct PackageInfo {
    /// Distribution name (`spakky-fastapi`).
    pub name: String,
    /// The version `uv.lock` pins; None without a lock.
    pub version: Option<String>,
    /// What `pyproject.toml` asks of the version (`>=16.0.0`); None when the
    /// project does not require the distribution itself.
    pub requirement: Option<String>,
    /// `framework`, `core`, `plugin`, `tool` (this command line) or `other`.
    pub role: &'static str,
    /// The name `spakky add` knows it by (`fastapi`).
    pub short_name: Option<String>,
    /// The catalog's category of a plugin (`web`).
    pub category: Option<String>,
    /// `official` for a package of the Spakky repository, `community` for
    /// another plugin; None for a distribution the catalog does not know.
    pub publisher: Option<Publisher>,
}

/// Describe the tools and, when `directory` is a project, the project.
pub fn info(directory: &Path, catalog: &Catalog, uv: &Uv) -> Result<InfoReport, Failure> {
    let directory = absolute(directory)?;
    let project = if directory.join(PROJECT_FILE).is_file() {
        Some(project(&Manifest::read(&directory)?, catalog))
    } else {
        None
    };
    Ok(InfoReport {
        cli: CliInfo {
            version: env!("CARGO_PKG_VERSION"),
        },
        uv: UvInfo {
            program: uv.program(),
            version: uv.version(),
        },
        project,
    })
}

fn project(manifest: &Manifest, catalog: &Catalog) -> ProjectInfo {
    let required = manifest.required();
    let requirement = |name: &str| {
        required
            .iter()
            .find(|(known, _)| known == name)
            .map(|(_, version)| version.clone())
    };
    let (packages_from, pinned): (&str, Vec<(String, Option<String>)>) = match manifest.locked() {
        Some(locked) => (
            LOCK_FILE,
            locked
                .into_iter()
                .map(|(name, version)| (name, Some(version)))
                .collect(),
        ),
        None => (
            PROJECT_FILE,
            required
                .iter()
                .map(|(name, _)| (name.clone(), None))
                .collect(),
        ),
    };
    let mut packages: Vec<PackageInfo> = pinned
        .into_iter()
        .filter_map(|(name, version)| {
            let known = catalog.packages().find(|package| package.package == name);
            (known.is_some() || name == FRAMEWORK || name.starts_with(DISTRIBUTION_PREFIX))
                .then_some((name, version, known))
        })
        .map(|(name, version, known)| {
            let role = match known {
                Some(package) if package.is_core() => CORE_ROLE,
                Some(_) => PLUGIN_ROLE,
                None if name == FRAMEWORK => FRAMEWORK_ROLE,
                None if name == COMMAND_LINE => TOOL_ROLE,
                None => OTHER_ROLE,
            };
            PackageInfo {
                requirement: requirement(&name),
                version,
                role,
                short_name: known.map(|package| package.name.clone()),
                category: known
                    .filter(|_| role == PLUGIN_ROLE)
                    .map(|package| package.category.clone()),
                publisher: known.map(|package| package.publisher),
                name,
            }
        })
        .collect();
    packages.sort_by(|left, right| left.name.cmp(&right.name));
    let plugins = packages
        .iter()
        .filter(|package| package.role == PLUGIN_ROLE)
        .filter_map(|package| package.short_name.clone())
        .collect();
    ProjectInfo {
        name: manifest.name(),
        version: manifest.version(),
        directory: manifest.directory().display().to_string(),
        package: manifest.package().ok(),
        run: RunInfo {
            kind: manifest.run_kind(),
            target: manifest.run_target(),
        },
        python: PythonInfo {
            pinned: pinned_python(manifest.directory()),
            requires: manifest.requires_python(),
        },
        packages_from,
        packages,
        plugins,
    }
}

/// The first line of `.python-version`.
pub fn pinned_python(directory: &Path) -> Option<String> {
    let text = fs::read_to_string(directory.join(PYTHON_VERSION_FILE)).ok()?;
    let version = text.lines().next()?.trim();
    (!version.is_empty()).then(|| version.to_owned())
}

impl InfoReport {
    pub fn describe(&self) -> String {
        const MISSING: &str = "-";
        let or_missing =
            |value: &Option<String>| value.clone().unwrap_or_else(|| MISSING.to_owned());
        let mut text = format!("spakky {}\n", self.cli.version);
        text += &match &self.uv.version {
            Some(version) => format!("uv {version}\n"),
            None => format!("uv: `{}` was not found\n", self.uv.program),
        };
        let Some(project) = &self.project else {
            return text;
        };
        text += &format!(
            "\nProject {} {}\n",
            or_missing(&project.name),
            or_missing(&project.version)
        );
        text += &format!("  {:<10} {}\n", "directory", project.directory);
        text += &format!("  {:<10} {}\n", "package", or_missing(&project.package));
        text += &format!(
            "  {:<10} {} {}\n",
            "run",
            or_missing(&project.run.kind),
            or_missing(&project.run.target)
        );
        text += &format!(
            "  {:<10} {} ({PYTHON_VERSION_FILE}), {} (requires-python)\n",
            "python",
            or_missing(&project.python.pinned),
            or_missing(&project.python.requires)
        );
        text += &format!("\nPackages ({})\n", project.packages_from);
        for package in &project.packages {
            let version = package
                .version
                .clone()
                .or_else(|| package.requirement.clone().filter(|text| !text.is_empty()))
                .unwrap_or_else(|| MISSING.to_owned());
            let community = match package.publisher {
                Some(Publisher::Community) => ", community",
                _ => "",
            };
            let role = match &package.category {
                Some(category) => format!("{} ({category}{community})", package.role),
                None => package.role.to_owned(),
            };
            text += &format!("  {:<22} {:<12} {role}\n", package.name, version);
        }
        text
    }
}
