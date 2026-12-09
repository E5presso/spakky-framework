//! What the scaffolding commands offer: project templates, the framework's
//! core packages and plugins, the kinds `spakky generate` writes, and the
//! ways `spakky run` starts a project.
//!
//! The command line's own part (templates, run kinds, generate kinds, plugin
//! categories) is `catalog.toml`, compiled into the executable. The packages
//! come from a list: the one published online, a copy of it in the user's
//! cache, or `plugins.json`, which is compiled in and built from the packages
//! of the repository. Plugins installed in a project are added to it.

use std::path::Path;

use serde::{Deserialize, Serialize};

use crate::failure::Failure;
use crate::installed;
use crate::listing::{ListInfo, Listing, Reach};
use crate::localized::{Lines, Text};

const CATALOG: &str = include_str!("../catalog.toml");
/// What every framework distribution name starts with (`spakky-fastapi`).
pub const DISTRIBUTION_PREFIX: &str = "spakky-";
/// The distribution every project depends on.
pub const FRAMEWORK: &str = "spakky";
/// Category of the packages under `core/`.
pub const CORE_CATEGORY: &str = "core";
/// Category of a plugin that names none.
pub const OTHER_CATEGORY: &str = "other";
/// A name this similar to a known one is offered as "did you mean".
const SUGGESTION_THRESHOLD: f64 = 0.6;
const PACKAGE_PLACEHOLDER: &str = "{package}";
const TARGET_PLACEHOLDER: &str = "{target}";

/// Everything the scaffolding commands offer.
#[derive(Debug, Clone, Serialize)]
pub struct Catalog {
    pub templates: Vec<Template>,
    pub core: Vec<Package>,
    pub plugins: Vec<Package>,
    pub generate: Vec<Kind>,
    /// The ways a project starts (`[tool.spakky.run] kind`).
    pub run: Vec<RunKind>,
    /// The categories plugins are listed under, in order.
    pub categories: Vec<Category>,
    /// Which list the packages were read from.
    pub list: ListInfo,
}

/// `catalog.toml`.
#[derive(Debug, Clone, Deserialize)]
struct Tools {
    #[serde(rename = "template")]
    templates: Vec<Template>,
    #[serde(rename = "generate")]
    generate: Vec<Kind>,
    #[serde(rename = "run")]
    run: Vec<RunKind>,
    #[serde(rename = "category")]
    categories: Vec<Category>,
}

/// A category plugins are listed under.
#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct Category {
    /// The name a package gives in its metadata (`messaging`).
    pub name: String,
    pub title: Text,
    /// Name of the codicon an editor draws next to the category (`mail`).
    pub icon: String,
}

/// One way a project starts.
#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct RunKind {
    /// `asgi`, `celery` or `module`.
    pub kind: String,
    pub description: Text,
    /// How a project of this kind runs, in a few words an editor shows (`Served by uvicorn`).
    pub summary: Text,
    /// The form of `[tool.spakky.run] target` (`<module>:<attribute>`).
    pub target: String,
    /// What `uv run` starts, with `{target}` for the target.
    pub command: Vec<String>,
    /// The Python module that is the program (`uvicorn`), which a debugger starts.
    pub module: String,
    /// The arguments of that module.
    pub arguments: Vec<String>,
    /// Arguments the command gets in a container image, where it has to listen on every interface.
    #[serde(default)]
    pub container: Vec<String>,
    /// The port the container image exposes.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub port: Option<u16>,
}

impl RunKind {
    /// `command` with the target filled in.
    pub fn command_for(&self, target: &str) -> Vec<String> {
        Self::filled(&self.command, target)
    }

    /// `module` with the target filled in.
    pub fn module_for(&self, target: &str) -> String {
        self.module.replace(TARGET_PLACEHOLDER, target)
    }

    /// `arguments` with the target filled in.
    pub fn arguments_for(&self, target: &str) -> Vec<String> {
        Self::filled(&self.arguments, target)
    }

    fn filled(words: &[String], target: &str) -> Vec<String> {
        words
            .iter()
            .map(|word| word.replace(TARGET_PLACEHOLDER, target))
            .collect()
    }
}

/// A project `spakky init` can create.
#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct Template {
    pub name: String,
    pub description: Text,
    /// What the template makes, in a few words an editor shows as a heading (`HTTP API with FastAPI`).
    pub title: Text,
    /// The code the project starts with, as one sentence an editor shows below the title.
    pub example: Text,
    /// Name of the codicon an editor draws next to the template (`globe`).
    pub icon: String,
    /// The classes `example` names that an event reaches instead of a call (`EventHandler`).
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub event_driven: Vec<String>,
    /// Plugins the example code of the template needs.
    pub plugins: Vec<String>,
    /// Templates of `templates/init/common` this template does not write, by their names below it.
    #[serde(default, skip_serializing)]
    pub omit: Vec<String>,
    /// Development dependencies the example code needs beyond the common tools.
    #[serde(default)]
    pub dev: Vec<String>,
    pub run: Run,
}

/// How a project is started; written to `[tool.spakky.run]`.
#[derive(Debug, Clone, Deserialize, Serialize, PartialEq, Eq)]
pub struct Run {
    /// `asgi`, `module` or `celery`.
    pub kind: String,
    /// `shop.main:api` for `asgi` and `celery`, `shop.main` for `module`.
    pub target: String,
}

impl Run {
    /// The run target of a template with the package name filled in.
    pub fn for_package(&self, package: &str) -> Self {
        Self {
            kind: self.kind.clone(),
            target: self.target.replace(PACKAGE_PLACEHOLDER, package),
        }
    }
}

/// Who publishes a package.
#[derive(Debug, Clone, Copy, Default, Deserialize, Serialize, PartialEq, Eq, PartialOrd, Ord)]
#[serde(rename_all = "lowercase")]
pub enum Publisher {
    /// A package of the Spakky repository.
    Official,
    /// Any other package: the Spakky project has not verified it.
    #[default]
    Community,
}

/// Where the command line learned about a package.
#[derive(Debug, Clone, Copy, Default, Deserialize, Serialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum Source {
    /// The list compiled into the executable.
    #[default]
    Builtin,
    /// The list published online, or the cached copy of it.
    Online,
    /// The environment of the project: a plugin that is in no list.
    Installed,
}

/// A distribution a project can depend on: a core package or a plugin.
#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct Package {
    /// Short name (`fastapi`).
    pub name: String,
    /// Distribution name on PyPI (`spakky-fastapi`).
    pub package: String,
    #[serde(default)]
    pub publisher: Publisher,
    #[serde(default, skip_deserializing)]
    pub source: Source,
    pub description: Text,
    #[serde(default = "Package::other_category")]
    pub category: String,
    /// Core packages application code imports when it uses this one.
    #[serde(default)]
    pub core: Vec<String>,
    /// Other distributions that are added with it, and removed with it:
    /// what the values of its `env` need to start (the database driver of
    /// the example connection string).
    #[serde(default)]
    pub dependencies: Vec<String>,
    /// The server an application with this package connects to when it starts (`redis`).
    /// Such an application does not start on a machine without that server.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub needs_service: Option<String>,
    /// The latest version on PyPI, when the list says; the built-in list does not.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub version: Option<String>,
    /// Variables written to `.env.example`.
    #[serde(default)]
    pub env: Vec<EnvironmentVariable>,
    /// Lines written as comments above the variables in `.env.example`.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub env_note: Option<Lines>,
}

impl Package {
    fn other_category() -> String {
        OTHER_CATEGORY.to_owned()
    }

    /// The name `spakky add` takes for a distribution: its name without `spakky-`.
    pub fn short_name(distribution: &str) -> String {
        match distribution.strip_prefix(DISTRIBUTION_PREFIX) {
            Some(short) if !short.is_empty() => short.to_owned(),
            _ => distribution.to_owned(),
        }
    }

    pub fn is_core(&self) -> bool {
        self.category == CORE_CATEGORY
    }

    pub fn is_community(&self) -> bool {
        self.publisher == Publisher::Community
    }
}

/// An environment variable a package reads, with a value to start from.
#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct EnvironmentVariable {
    pub name: String,
    pub example: String,
    /// Whether the package fails to start without it.
    #[serde(default)]
    pub required: bool,
    /// Whether `.env.example` sets it although it has a default: the other
    /// values of the example only work together with this one.
    #[serde(default)]
    pub set: bool,
}

/// One thing `spakky generate` writes.
#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct Kind {
    pub name: String,
    #[serde(default)]
    pub aliases: Vec<String>,
    pub description: Text,
    /// The layer an editor lists the kind under: `domain`, `application`,
    /// `interfaces`, `infrastructure`, or `plugin`.
    pub category: String,
    /// Name of the codicon an editor draws next to the kind (`database`).
    pub icon: String,
    /// Where the file goes, below `src/<package>/`.
    pub directory: String,
    /// What the class name ends with (`Controller`).
    pub suffix: String,
    /// Distributions the generated code imports.
    pub requires: Vec<String>,
}

impl Catalog {
    /// The catalog compiled into the executable: no network, no cache, no project.
    pub fn load() -> Result<Self, Failure> {
        Self::resolve(&Listing::built_in(), Reach::Cached, None)
    }

    /// The catalog with the packages of the list `listing` finds, and, for a
    /// project, the plugins installed in its environment that no list knows.
    pub fn resolve(
        listing: &Listing,
        reach: Reach,
        project: Option<&Path>,
    ) -> Result<Self, Failure> {
        let tools: Tools = toml::from_str(CATALOG)
            .map_err(|error| Failure::failed(format!("the built-in catalog is broken: {error}")))?;
        let (mut packages, list) = listing.packages(reach)?;
        if let Some(project) = project {
            packages.extend(installed::plugins(project));
        }
        Ok(Self::assembled(tools, packages, list))
    }

    /// Sort the packages into core packages and plugins. A distribution that
    /// is listed twice keeps its first entry, and a short name that is taken
    /// gives way to the distribution name.
    fn assembled(tools: Tools, packages: Vec<Package>, list: ListInfo) -> Self {
        let mut kept: Vec<Package> = Vec::new();
        for mut package in packages {
            if kept.iter().any(|known| known.package == package.package) {
                continue;
            }
            if kept.iter().any(|known| known.name == package.name) {
                package.name.clone_from(&package.package);
            }
            kept.push(package);
        }
        let order = |package: &Package| {
            tools
                .categories
                .iter()
                .position(|category| category.name == package.category)
                .unwrap_or(tools.categories.len())
        };
        kept.sort_by(|left, right| {
            (order(left), &left.category, left.publisher, &left.name).cmp(&(
                order(right),
                &right.category,
                right.publisher,
                &right.name,
            ))
        });
        let (core, plugins) = kept.into_iter().partition(Package::is_core);
        Self {
            templates: tools.templates,
            core,
            plugins,
            generate: tools.generate,
            run: tools.run,
            categories: tools.categories,
            list,
        }
    }

    /// Every package: the plugins, then the core packages.
    pub fn packages(&self) -> impl Iterator<Item = &Package> + Clone {
        self.plugins.iter().chain(&self.core)
    }

    /// The plugin or core package called `name` (`fastapi` or `spakky-fastapi`).
    pub fn package(&self, name: &str) -> Option<&Package> {
        let wanted = name.trim().to_ascii_lowercase().replace(['_', '.'], "-");
        self.packages()
            .find(|package| package.package == wanted)
            .or_else(|| self.packages().find(|package| package.name == wanted))
    }

    /// The package called `name`, or a usage failure that offers the closest names.
    pub fn require_package(&self, name: &str) -> Result<&Package, Failure> {
        self.package(name).ok_or_else(|| {
            let known = self.packages().map(|p| p.name.as_str());
            let wanted = name.trim().to_ascii_lowercase();
            let wanted = wanted.strip_prefix(DISTRIBUTION_PREFIX).unwrap_or(&wanted);
            Failure::usage(format!(
                "unknown plugin '{name}'{}. Run `spakky catalog` to list them.",
                Self::did_you_mean(wanted, known)
            ))
        })
    }

    /// The way to start a project called `kind`, or a usage failure that lists them.
    pub fn run_kind(&self, kind: &str) -> Result<&RunKind, Failure> {
        self.run
            .iter()
            .find(|known| known.kind == kind)
            .ok_or_else(|| {
                let known = self.run.iter().map(|known| known.kind.as_str());
                Failure::usage(format!(
                    "unknown run kind '{kind}'{}. Kinds: {}.",
                    Self::did_you_mean(kind, known.clone()),
                    known.collect::<Vec<_>>().join(", ")
                ))
            })
    }

    pub fn template(&self, name: &str) -> Result<&Template, Failure> {
        self.templates
            .iter()
            .find(|template| template.name == name)
            .ok_or_else(|| {
                let known = self.templates.iter().map(|template| template.name.as_str());
                Failure::usage(format!(
                    "unknown template '{name}'{}. Templates: {}.",
                    Self::did_you_mean(name, known.clone()),
                    known.collect::<Vec<_>>().join(", ")
                ))
            })
    }

    /// The generate kind called `name`, in any spelling (`value-object`, `ValueObject`, `vo`).
    pub fn kind(&self, name: &str) -> Result<&Kind, Failure> {
        let wanted = heck::ToKebabCase::to_kebab_case(name);
        self.generate
            .iter()
            .find(|kind| kind.name == wanted || kind.aliases.contains(&wanted))
            .ok_or_else(|| {
                let known = self.generate.iter().map(|kind| kind.name.as_str());
                Failure::usage(format!(
                    "unknown kind '{name}'{}. Kinds: {}.",
                    Self::did_you_mean(&wanted, known.clone()),
                    known.collect::<Vec<_>>().join(", ")
                ))
            })
    }

    /// ` (did you mean 'fastapi'?)` for the known names closest to `wanted`, or nothing.
    fn did_you_mean<'a>(wanted: &str, known: impl Iterator<Item = &'a str>) -> String {
        let mut close: Vec<(f64, &str)> = known
            .map(|name| {
                let typed = strsim::normalized_damerau_levenshtein(wanted, name);
                (strsim::jaro_winkler(wanted, name).max(typed), name)
            })
            .filter(|(score, _)| *score >= SUGGESTION_THRESHOLD)
            .collect();
        close.sort_by(|left, right| right.0.total_cmp(&left.0).then(left.1.cmp(right.1)));
        match close.first() {
            Some((_, name)) => format!(" (did you mean '{name}'?)"),
            None => String::new(),
        }
    }
}
