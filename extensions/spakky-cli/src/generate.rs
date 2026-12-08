//! `spakky generate`: one class of a kind, with its test, in an existing project.

use std::fs;
use std::path::{Path, PathBuf};

use serde::Serialize;
use serde_json::{Value, json};

use crate::catalog::{Catalog, DISTRIBUTION_PREFIX, Kind};
use crate::failure::Failure;
use crate::layout::DEFAULT_WIDTH;
use crate::manifest::{Manifest, PACKAGE_KEY, SPAKKY_TABLE};
use crate::naming::Name;
use crate::plan::Plan;
use crate::run::absolute;
use crate::templates::Templates;
use crate::uv::Uv;

const TEMPLATE_ROOT: &str = "generate";
const SOURCE_TEMPLATE: &str = "source.py.jinja";
const TEST_TEMPLATE: &str = "test.py.jinja";
const SOURCE_DIRECTORY: &str = "src";
const TEST_DIRECTORY: &str = "tests";
const TEST_PREFIX: &str = "test_";
const PYTHON_EXTENSION: &str = ".py";
const PACKAGE_FILE: &str = "__init__.py";
const HIDDEN_PREFIX: char = '.';
const CACHE_DIRECTORY: &str = "__pycache__";

/// The kind that writes a plugin package instead of a class inside the application package.
const PLUGIN_KIND: &str = "plugin";
/// The kinds that are written for a class that already exists, and how to create that class.
const KINDS_WITH_TARGET: [(&str, &[&str], &str); 2] = [
    ("repository", &[""], "aggregate"),
    ("event-handler", &["", "IntegrationEvent"], "domain-event"),
];

/// What `spakky generate` was asked to do.
#[derive(Debug, Clone)]
pub struct GenerateOptions {
    pub kind: String,
    pub name: String,
    pub project: PathBuf,
    /// Directory to write into, relative to the project, instead of the kind's own.
    pub path: Option<String>,
    /// Whether the test file is written too.
    pub test: bool,
    /// Whether to only list the files.
    pub dry_run: bool,
    /// Whether the written files are sorted and formatted with the project's `ruff`.
    pub format: bool,
}

/// What `spakky generate` did, or would do.
#[derive(Debug, Serialize)]
pub struct GenerateReport {
    pub kind: String,
    /// The class written, or the distribution name of a plugin.
    pub name: String,
    /// `[project] name`; None when the directory has no `pyproject.toml` with a name.
    pub project: Option<String>,
    /// The project directory, from the root of the file system.
    pub directory: String,
    /// The files, relative to `directory`, with `/` between the parts.
    pub files: Vec<String>,
    pub dry_run: bool,
    /// Whether the project's `ruff` sorted the imports and formatted the files.
    pub formatted: bool,
}

/// The kinds whose template also declares a class named by the name without the suffix
/// (`Audit` of `AuditAspect`).
const KINDS_WITH_STEM_CLASS: [&str; 1] = ["aspect"];

/// Write the files of one kind, or list them when `dry_run` is set.
pub fn generate(
    options: &GenerateOptions,
    catalog: &Catalog,
    templates: &Templates,
    uv: &Uv,
) -> Result<GenerateReport, Failure> {
    let kind = catalog.kind(&options.kind)?;
    let (name, plan) = if kind.name == PLUGIN_KIND {
        plugin(options, templates)?
    } else {
        class(options, kind, catalog, templates)?
    };
    let files = plan.paths();
    let mut formatted = false;
    if options.dry_run {
        let conflicts = plan.conflicts();
        if !conflicts.is_empty() {
            return Err(Failure::failed(format!(
                "refusing to overwrite existing files: {}",
                conflicts.join(", ")
            )));
        }
    } else {
        plan.write()?;
        let python: Vec<String> = files
            .iter()
            .filter(|path| path.ends_with(PYTHON_EXTENSION))
            .cloned()
            .collect();
        // A project without an environment or an installed `ruff` keeps the
        // files as the templates wrote them; `uv` is not started where it
        // would create an environment only to find no `ruff` in it.
        formatted = options.format
            && kind.name != PLUGIN_KIND
            && Uv::has_environment(&options.project)
            && uv.tidy(&options.project, &python).is_ok();
    }
    Ok(GenerateReport {
        kind: kind.name.clone(),
        name,
        project: Manifest::name_of(&options.project),
        directory: absolute(&options.project)?.display().to_string(),
        files,
        dry_run: options.dry_run,
        formatted,
    })
}

/// The plan of a class inside the application package, and the class name.
fn class(
    options: &GenerateOptions,
    kind: &Kind,
    catalog: &Catalog,
    templates: &Templates,
) -> Result<(String, Plan), Failure> {
    let manifest = Manifest::read(&options.project)?;
    let package = manifest.package()?;
    let width = manifest.line_width().unwrap_or(DEFAULT_WIDTH);
    let installed = manifest.distributions();
    for distribution in &kind.requires {
        if !installed.contains(&Manifest::normalized(distribution)) {
            let remedy = match catalog.package(distribution) {
                Some(package) => format!("spakky add {}", package.name),
                None => format!("uv add {distribution}"),
            };
            return Err(Failure::failed(format!(
                "`{}` needs {distribution}, which this project does not depend on. Run `{remedy}` first.",
                kind.name
            )));
        }
    }

    let given = Name::spelled(&options.name)?;
    if !kind.suffix.is_empty() && given.pascal == kind.suffix {
        return Err(Failure::usage(format!(
            "'{}' is only the suffix of a {}: give it a name, like `Order{}`",
            options.name, kind.name, kind.suffix
        )));
    }
    // What must not be a keyword is what gets written: `None` is no class,
    // `NoneController` in `none_controller.py` is.
    let class = given.with_suffix(&kind.suffix)?.importable()?;
    let stem = class.without_suffix(&kind.suffix)?;
    let stem = if KINDS_WITH_STEM_CLASS.contains(&kind.name.as_str()) {
        stem.importable()?
    } else {
        stem
    };

    let package_directory = format!("{SOURCE_DIRECTORY}/{package}");
    let directory = match &options.path {
        Some(path) => relative_directory(path)?,
        None => format!("{package_directory}/{}", kind.directory),
    };
    // Directories are compared whole: `src/shop_extra` is not inside `src/shop`.
    let Some(inside) = below(&directory, &package_directory) else {
        return Err(Failure::usage(format!(
            "--path '{directory}' is outside the application package: \
             give a directory at or below {package_directory}/, the package of [tool.{SPAKKY_TABLE}] {PACKAGE_KEY}"
        )));
    };
    let importable = directory
        .strip_prefix(&format!("{SOURCE_DIRECTORY}/"))
        .unwrap_or(&directory);
    if !importable.split('/').all(Name::is_package) {
        return Err(Failure::usage(format!(
            "'{directory}' cannot be imported: every directory must be a Python package name"
        )));
    }
    let module = format!("{}.{}", importable.replace('/', "."), class.snake);

    let target = KINDS_WITH_TARGET
        .iter()
        .find(|(name, _, _)| *name == kind.name)
        .map(|(_, suffixes, creator)| existing_class(&options.project, &stem, suffixes, creator))
        .transpose()?;
    let context = json!({
        "package": package,
        "class_name": class.pascal,
        "snake": class.snake,
        "module": module,
        "stem": stem_context(&stem),
        "target": target,
    });

    let mut plan = Plan::new(&options.project);
    let mut current = package_directory.clone();
    plan.add_if_missing(&format!("{current}/{PACKAGE_FILE}"), String::new());
    for part in &inside {
        current = format!("{current}/{part}");
        plan.add_if_missing(&format!("{current}/{PACKAGE_FILE}"), String::new());
    }
    let kind_templates = format!("{TEMPLATE_ROOT}/{}", kind.name);
    plan.add(
        &format!("{directory}/{}{PYTHON_EXTENSION}", class.snake),
        templates.render(
            &format!("{kind_templates}/{SOURCE_TEMPLATE}"),
            &context,
            width,
        )?,
    );
    if options.test {
        let test_directory = std::iter::once(TEST_DIRECTORY)
            .chain(inside.iter().copied())
            .collect::<Vec<_>>()
            .join("/");
        plan.add(
            &format!(
                "{test_directory}/{TEST_PREFIX}{}{PYTHON_EXTENSION}",
                class.snake
            ),
            templates.render(
                &format!("{kind_templates}/{TEST_TEMPLATE}"),
                &context,
                width,
            )?,
        );
    }
    Ok((class.pascal, plan))
}

/// The plan of a plugin package `spakky-<name>`, and its distribution name.
fn plugin(options: &GenerateOptions, templates: &Templates) -> Result<(String, Plan), Failure> {
    let given = Name::parse(&options.name)?;
    let stem = match given.kebab.strip_prefix(DISTRIBUTION_PREFIX) {
        Some(rest) if !rest.is_empty() => Name::parse(rest)?,
        _ => given,
    };
    let distribution = format!("{DISTRIBUTION_PREFIX}{}", stem.kebab);
    let root = match &options.path {
        Some(path) => format!("{}/{distribution}", relative_directory(path)?),
        None => distribution.clone(),
    };
    let context = json!({ "stem": stem_context(&stem) });
    let directory = format!("{TEMPLATE_ROOT}/{PLUGIN_KIND}");
    let test_prefix = format!("{TEST_DIRECTORY}/");
    let mut plan = Plan::new(&options.project);
    for name in templates.under(&directory) {
        let target = Templates::target(&name, &directory, "", &stem.snake);
        if options.test || !target.starts_with(&test_prefix) {
            plan.add(
                &format!("{root}/{target}"),
                templates.render(&name, &context, DEFAULT_WIDTH)?,
            );
        }
    }
    Ok((distribution, plan))
}

/// The directories from `ancestor` down to `directory`, when `directory` is `ancestor` or below it.
///
/// Both are `/`-separated and compared one directory name at a time.
fn below<'a>(directory: &'a str, ancestor: &str) -> Option<Vec<&'a str>> {
    let mut parts = directory.split('/');
    for expected in ancestor.split('/') {
        if parts.next() != Some(expected) {
            return None;
        }
    }
    Some(parts.collect())
}

/// The spellings of a name the templates use.
fn stem_context(stem: &Name) -> Value {
    let words = stem.snake.replace('_', " ");
    let plural = if let Some(root) = stem.kebab.strip_suffix('y') {
        format!("{root}ies")
    } else if stem.kebab.ends_with('s') {
        stem.kebab.clone()
    } else {
        format!("{}s", stem.kebab)
    };
    json!({
        "pascal": stem.pascal,
        "snake": stem.snake,
        "kebab": stem.kebab,
        "upper": stem.snake.to_ascii_uppercase(),
        "words": words,
        "plural_kebab": plural,
    })
}

/// A directory inside the project, as given on the command line, without `./` and trailing `/`.
fn relative_directory(path: &str) -> Result<String, Failure> {
    let parts: Vec<&str> = path
        .split(['/', '\\'])
        .filter(|part| !part.is_empty() && *part != ".")
        .collect();
    if Path::new(path).is_absolute() || parts.contains(&"..") || parts.is_empty() {
        return Err(Failure::usage(format!(
            "--path '{path}' must be a directory inside the project, relative to it"
        )));
    }
    Ok(parts.join("/"))
}

/// The class a repository or an event handler is written for: its name and module.
///
/// The class is looked up by name in the `*.py` files under `src/`.
fn existing_class(
    project: &Path,
    stem: &Name,
    suffixes: &[&str],
    creator: &str,
) -> Result<Value, Failure> {
    let mut files = Vec::new();
    collect_python(&project.join(SOURCE_DIRECTORY), &mut Vec::new(), &mut files);
    files.sort();
    for suffix in suffixes {
        let class_name = format!("{}{suffix}", stem.pascal);
        let declarations = [
            format!("class {class_name}("),
            format!("class {class_name}:"),
        ];
        let found = files.iter().find(|(_, text)| {
            text.lines()
                .any(|line| declarations.iter().any(|start| line.starts_with(start)))
        });
        if let Some((module, _)) = found {
            return Ok(json!({"class_name": class_name, "module": module}));
        }
    }
    Err(Failure::failed(format!(
        "no class `{}` under {SOURCE_DIRECTORY}/. Create it first: `spakky generate {creator} {}`.",
        stem.pascal, stem.pascal
    )))
}

/// Every `*.py` under `directory` as (dotted module, text).
fn collect_python(directory: &Path, prefix: &mut Vec<String>, files: &mut Vec<(String, String)>) {
    let Ok(entries) = fs::read_dir(directory) else {
        return;
    };
    for entry in entries.flatten() {
        let name = entry.file_name().to_string_lossy().into_owned();
        let path = entry.path();
        if path.is_dir() {
            if !name.starts_with(HIDDEN_PREFIX) && name != CACHE_DIRECTORY {
                prefix.push(name);
                collect_python(&path, prefix, files);
                prefix.pop();
            }
        } else if let Some(stem) = name.strip_suffix(PYTHON_EXTENSION)
            && let Ok(text) = fs::read_to_string(&path)
        {
            let mut module = prefix.clone();
            module.push(stem.to_owned());
            files.push((module.join("."), text));
        }
    }
}
