//! What the scaffolding commands offer: project templates, the framework's
//! core packages and plugins, the kinds `spakky generate` writes, and the
//! ways `spakky run` starts a project.
//!
//! The data is `catalog.toml`, compiled into the executable.

use serde::{Deserialize, Serialize};

use crate::failure::Failure;

const CATALOG: &str = include_str!("../catalog.toml");
/// What every framework distribution name starts with (`spakky-fastapi`).
pub const DISTRIBUTION_PREFIX: &str = "spakky-";
/// The distribution every project depends on.
pub const FRAMEWORK: &str = "spakky";
/// Category of the packages under `core/`.
pub const CORE_CATEGORY: &str = "core";
/// A name this similar to a known one is offered as "did you mean".
const SUGGESTION_THRESHOLD: f64 = 0.6;
const PACKAGE_PLACEHOLDER: &str = "{package}";
const TARGET_PLACEHOLDER: &str = "{target}";

/// Everything in `catalog.toml`.
#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct Catalog {
    #[serde(rename(deserialize = "template"))]
    pub templates: Vec<Template>,
    #[serde(rename(deserialize = "core"))]
    pub core: Vec<Package>,
    #[serde(rename(deserialize = "plugin"))]
    pub plugins: Vec<Package>,
    #[serde(rename(deserialize = "generate"))]
    pub generate: Vec<Kind>,
    /// The ways a project starts (`[tool.spakky.run] kind`).
    #[serde(rename(deserialize = "run"))]
    pub run: Vec<RunKind>,
}

/// One way a project starts.
#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct RunKind {
    /// `asgi`, `celery` or `module`.
    pub kind: String,
    pub description: String,
    /// How a project of this kind runs, in a few words an editor shows (`Served by uvicorn`).
    pub summary: String,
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
    pub description: String,
    /// What the template makes, in a few words an editor shows as a heading (`HTTP API with FastAPI`).
    pub title: String,
    /// The code the project starts with, as one sentence an editor shows below the title.
    pub example: String,
    /// Name of the codicon an editor draws next to the template (`globe`).
    pub icon: String,
    /// Plugins the example code of the template needs.
    pub plugins: Vec<String>,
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

/// A framework distribution a project can depend on.
#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct Package {
    /// Short name (`fastapi`).
    pub name: String,
    /// Distribution name on PyPI (`spakky-fastapi`).
    pub package: String,
    pub description: String,
    #[serde(default = "Package::core_category")]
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
    /// What the names of its environment variables start with.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub env_prefix: Option<String>,
    #[serde(default)]
    pub env: Vec<EnvironmentVariable>,
    /// Lines written as comments above the variables in `.env.example`.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub env_note: Vec<String>,
    /// Variables the package reads that `.env.example` leaves out.
    #[serde(default, skip_serializing)]
    pub env_omitted: Vec<String>,
}

impl Package {
    fn core_category() -> String {
        CORE_CATEGORY.to_owned()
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
    pub description: String,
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
    pub fn load() -> Result<Self, Failure> {
        toml::from_str(CATALOG)
            .map_err(|error| Failure::failed(format!("the built-in catalog is broken: {error}")))
    }

    /// The plugin or core package called `name` (`fastapi` or `spakky-fastapi`).
    pub fn package(&self, name: &str) -> Option<&Package> {
        let wanted = name.trim().to_ascii_lowercase().replace('_', "-");
        self.plugins
            .iter()
            .chain(&self.core)
            .find(|package| package.name == wanted || package.package == wanted)
    }

    /// The package called `name`, or a usage failure that offers the closest names.
    pub fn require_package(&self, name: &str) -> Result<&Package, Failure> {
        self.package(name).ok_or_else(|| {
            let known = self
                .plugins
                .iter()
                .chain(&self.core)
                .map(|p| p.name.as_str());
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
