//! `spakky init`: a new project from a template.

use std::fs;
use std::path::PathBuf;

use serde::Serialize;
use serde_json::json;

use crate::catalog::{CORE_CATEGORY, Catalog, FRAMEWORK, Package, Run, Template};
use crate::envfile::EnvFile;
use crate::failure::Failure;
use crate::image;
use crate::layout::DEFAULT_WIDTH;
use crate::naming::Name;
use crate::plan::{Plan, occupied};
use crate::prompt::Prompt;
use crate::run::absolute;
use crate::templates::Templates;
use crate::uv::Uv;

/// Python version of a new project unless `--python` says otherwise.
pub const DEFAULT_PYTHON: &str = "3.12";
/// The oldest Python minor version the framework runs on (3.12).
const OLDEST_PYTHON_MINOR: u32 = 12;
const PYTHON_MAJOR: &str = "3";
const COMMON_TEMPLATES: &str = "init/common";
const TEMPLATE_ROOT: &str = "init";
/// Development tools every new project gets.
///
/// The generated README runs the project with `spakky run`, `spakky test` and
/// `spakky check`, so the project needs a command line at least as new as this one.
const DEVELOPMENT_TOOLS: [&str; 5] = [
    "pytest",
    "pytest-asyncio",
    "ruff",
    "pyrefly",
    concat!("spakky-cli>=", env!("CARGO_PKG_VERSION")),
];
const PYTHON_EXTENSION: &str = ".py";
/// What `uv add` creates in a project directory: its environment and its lock file.
const UV_LEAVES: [&str; 2] = [".venv", "uv.lock"];

const NAME_QUESTION: &str = "Project name";
const TEMPLATE_QUESTION: &str = "Template";
const PLUGIN_QUESTION: &str = "Plugins (space to select, enter to confirm)";

/// What `spakky init` was asked to do.
#[derive(Debug, Clone)]
pub struct InitOptions {
    pub name: Option<String>,
    pub template: Option<String>,
    pub plugins: Vec<String>,
    pub package: Option<String>,
    pub python: String,
    /// The directory the project directory is created in.
    pub directory: PathBuf,
    /// Whether `uv` adds the dependencies; otherwise they are written without versions.
    pub sync: bool,
    /// Whether a project directory that holds files already is accepted.
    pub force: bool,
    /// Whether the project gets a `Dockerfile` and a `.dockerignore`.
    pub docker: bool,
    /// Whether to only say what would be created: no file is written and `uv` is not run.
    pub dry_run: bool,
    /// Whether the report of a dry run carries the content of every file.
    pub contents: bool,
}

/// What `spakky init` asks when someone is there to answer.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Questions {
    pub name: bool,
    pub template: bool,
    pub plugins: bool,
}

impl Questions {
    /// The questions `options` leave open.
    ///
    /// The name and the template are asked when they are missing. The plugins
    /// are offered only in a run that already asks one of those two, and only
    /// when no `--plugin` was given: `spakky init shop --template web` is a
    /// complete command and asks nothing.
    pub fn of(options: &InitOptions) -> Self {
        let name = options.name.is_none();
        let template = options.template.is_none();
        Self {
            name,
            template,
            plugins: (name || template) && options.plugins.is_empty(),
        }
    }
}

/// What `spakky init` did.
#[derive(Debug, Serialize)]
pub struct InitReport {
    pub project: String,
    pub package: String,
    pub template: String,
    /// Short names of the plugins of the project, the template's own first.
    pub plugins: Vec<String>,
    /// Short names of the core packages those plugins come with.
    pub core: Vec<String>,
    pub python: String,
    /// The project directory, from the root of the file system.
    pub directory: String,
    pub run: Run,
    /// Whether `uv` installed the dependencies.
    pub synced: bool,
    /// The files created, relative to `directory`.
    pub files: Vec<String>,
    /// Whether nothing was written: the report is what the command would do.
    pub dry_run: bool,
    /// The distributions the project depends on, the framework first.
    pub dependencies: Vec<String>,
    /// The distributions of the development group.
    pub dev_dependencies: Vec<String>,
    /// The content of every file of `files`, in the same order; only in a dry run that asked for it.
    ///
    /// `pyproject.toml` lists the dependencies without versions: `uv` writes the version bounds
    /// when the project is created.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub contents: Option<Vec<FileContent>>,
}

/// One file `spakky init` would write.
#[derive(Debug, Serialize, PartialEq, Eq)]
pub struct FileContent {
    /// Relative to the project directory.
    pub path: String,
    pub content: String,
}

/// Create the project. `prompt` is someone to ask for what `options` leaves out, if anyone is there.
pub fn init(
    options: &InitOptions,
    catalog: &Catalog,
    templates: &Templates,
    uv: &Uv,
    prompt: Option<&dyn Prompt>,
) -> Result<InitReport, Failure> {
    let name = match (&options.name, prompt) {
        (Some(name), _) => name.clone(),
        (None, Some(prompt)) => prompt.text(NAME_QUESTION)?,
        (None, None) => {
            return Err(Failure::usage(
                "missing project name: pass it as `spakky init <NAME>`",
            ));
        }
    };
    // The project name becomes a distribution name; only the package has to be importable.
    let spelled = Name::spelled(&name)?;
    let project = spelled.kebab;
    let package = match &options.package {
        Some(package) => package.clone(),
        None => spelled.snake,
    };
    if !Name::is_package(&package) {
        return Err(Failure::usage(format!(
            "'{package}' is not a valid Python package name: use lowercase letters, digits and '_'"
        )));
    }
    check_python(&options.python)?;
    let template = match (&options.template, prompt) {
        (Some(template), _) => catalog.template(template)?,
        (None, Some(prompt)) => {
            let choices: Vec<String> = catalog
                .templates
                .iter()
                .map(|template| format!("{} - {}", template.name, template.description.en))
                .collect();
            &catalog.templates[prompt.one(TEMPLATE_QUESTION, &choices)?]
        }
        (None, None) => {
            let known: Vec<&str> = catalog.templates.iter().map(|t| t.name.as_str()).collect();
            return Err(Failure::usage(format!(
                "missing template: pass --template <{}>",
                known.join("|")
            )));
        }
    };
    let packages = chosen_packages(options, catalog, template, prompt)?;

    let root = options.directory.join(&project);
    if !options.force && holds_files(&root) {
        return Err(Failure::failed(format!(
            "{} exists and is not empty. Pass --force to add the project files to it; \
             existing files are never overwritten.",
            root.display()
        )));
    }

    let run = template.run.for_package(&package);
    let mut distributions: Vec<String> = std::iter::once(FRAMEWORK.to_owned())
        .chain(packages.iter().map(|package| package.package.clone()))
        .collect();
    for dependency in packages.iter().flat_map(|package| &package.dependencies) {
        if !distributions.contains(dependency) {
            distributions.push(dependency.clone());
        }
    }
    let development: Vec<String> = DEVELOPMENT_TOOLS
        .iter()
        .map(|tool| (*tool).to_owned())
        .chain(template.dev.iter().cloned())
        .collect();
    let names: Vec<&str> = packages
        .iter()
        .map(|package| package.name.as_str())
        .collect();
    let environment = packages
        .iter()
        .fold(String::new(), |text, package| EnvFile::with(&text, package));
    let unresolved: &[String] = &[];
    let resolved_later = options.sync && !options.dry_run;
    let context = json!({
        "project": project,
        "package": package,
        "description": format!("{project}: a Spakky application"),
        "python": options.python,
        "template": template.name,
        "plugins": names,
        "run": run,
        "docker": options.docker,
        "env": environment,
        // With `uv`, the dependencies are added afterwards so that they get version bounds.
        // A dry run adds nothing afterwards, so its files name them as they are known now.
        "dependencies": if resolved_later { unresolved } else { &distributions },
        "dev_dependencies": if resolved_later { unresolved } else { &development },
    });

    let mut plan = Plan::new(&root);
    let specific = format!("{TEMPLATE_ROOT}/{}", template.name);
    for directory in [COMMON_TEMPLATES, specific.as_str()] {
        for name in templates.under(directory) {
            if directory == COMMON_TEMPLATES
                && template
                    .omit
                    .iter()
                    .any(|omitted| name == format!("{COMMON_TEMPLATES}/{omitted}"))
            {
                continue;
            }
            plan.add(
                &Templates::target(&name, directory, &package, ""),
                templates.render(&name, &context, DEFAULT_WIDTH)?,
            );
        }
    }
    if options.docker {
        let kind = catalog.run_kind(&run.kind)?;
        for (path, content) in image::files(templates, &options.python, kind, &run.target)? {
            plan.add(&path, content);
        }
    }
    if options.dry_run {
        plan.check()?;
    } else {
        // What `uv` creates in a directory that was there before is taken back too.
        let present: Vec<bool> = UV_LEAVES
            .iter()
            .map(|name| occupied(&root.join(name)))
            .collect();
        let written = plan.write()?;
        if options.sync {
            let python: Vec<String> = plan
                .paths()
                .into_iter()
                .filter(|path| path.ends_with(PYTHON_EXTENSION))
                .collect();
            let installed = uv
                .add(&root, &distributions, false)
                .and_then(|()| uv.add(&root, &development, true))
                .and_then(|()| uv.tidy(&root, &python));
            if let Err(failure) = installed {
                for (name, was_present) in UV_LEAVES.iter().zip(present) {
                    if !was_present {
                        remove(&root.join(name));
                    }
                }
                written.rollback();
                return Err(failure);
            }
        }
    }
    Ok(InitReport {
        project,
        package,
        template: template.name.clone(),
        plugins: short_names(&packages, false),
        core: short_names(&packages, true),
        python: options.python.clone(),
        directory: absolute(&root)?.display().to_string(),
        run,
        synced: options.sync && !options.dry_run,
        files: plan.paths(),
        dry_run: options.dry_run,
        dependencies: distributions,
        dev_dependencies: development,
        contents: (options.dry_run && options.contents).then(|| {
            plan.files()
                .iter()
                .map(|file| FileContent {
                    path: file.path.clone(),
                    content: file.content.clone(),
                })
                .collect()
        }),
    })
}

/// The packages of the project: the template's plugins, the chosen ones, and
/// the core packages they come with, each once, in that order.
fn chosen_packages<'a>(
    options: &InitOptions,
    catalog: &'a Catalog,
    template: &Template,
    prompt: Option<&dyn Prompt>,
) -> Result<Vec<&'a Package>, Failure> {
    let mut chosen: Vec<String> = template.plugins.clone();
    match prompt {
        Some(prompt) if Questions::of(options).plugins => {
            let offered: Vec<&Package> = catalog
                .plugins
                .iter()
                .filter(|plugin| !template.plugins.contains(&plugin.name))
                .collect();
            let choices: Vec<String> = offered
                .iter()
                .map(|plugin| {
                    format!(
                        "{} ({}) - {}",
                        plugin.name, plugin.category, plugin.description.en
                    )
                })
                .collect();
            for index in prompt.many(PLUGIN_QUESTION, &choices)? {
                chosen.push(offered[index].name.clone());
            }
        }
        _ => chosen.extend(options.plugins.iter().cloned()),
    }
    let mut packages: Vec<&Package> = Vec::new();
    for name in &chosen {
        let package = catalog.require_package(name)?;
        let with_core = std::iter::once(Ok(package)).chain(
            package
                .core
                .iter()
                .map(|core| catalog.require_package(core)),
        );
        for package in with_core {
            let package = package?;
            if !packages
                .iter()
                .any(|known| known.package == package.package)
            {
                packages.push(package);
            }
        }
    }
    Ok(packages)
}

/// The short names of the core packages among `packages`, or of the plugins.
fn short_names(packages: &[&Package], core: bool) -> Vec<String> {
    packages
        .iter()
        .filter(|package| (package.category == CORE_CATEGORY) == core)
        .map(|package| package.name.clone())
        .collect()
}

fn check_python(version: &str) -> Result<(), Failure> {
    let supported = version
        .split_once('.')
        .filter(|(major, _)| *major == PYTHON_MAJOR)
        // Digits only and no leading zero: `3.012` and `3.+12` parse as numbers,
        // and `uv` and `.python-version` read neither as 3.12.
        .filter(|(_, minor)| {
            !minor.starts_with('0') && minor.bytes().all(|byte| byte.is_ascii_digit())
        })
        .and_then(|(_, minor)| minor.parse::<u32>().ok())
        .is_some_and(|minor| minor >= OLDEST_PYTHON_MINOR);
    if supported {
        Ok(())
    } else {
        Err(Failure::usage(format!(
            "'{version}' is not a supported Python version: use {PYTHON_MAJOR}.{OLDEST_PYTHON_MINOR} or newer, written like {DEFAULT_PYTHON}"
        )))
    }
}

fn holds_files(directory: &std::path::Path) -> bool {
    fs::read_dir(directory).is_ok_and(|mut entries| entries.next().is_some())
}

/// Remove a file or a directory with what it holds; a link is removed, not what it leads to.
fn remove(path: &std::path::Path) {
    let Ok(metadata) = fs::symlink_metadata(path) else {
        return;
    };
    // Something that cannot be removed stays; the failure of `uv` is what gets reported.
    let _ = if metadata.is_dir() {
        fs::remove_dir_all(path)
    } else {
        fs::remove_file(path)
    };
}
