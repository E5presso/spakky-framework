//! `spakky image`: the container image of a project.
//!
//! A project without a `Dockerfile` gets one, with a `.dockerignore`, laid out
//! as uv's Docker guide describes a multi-stage build. A `Dockerfile` that is
//! there is the project's own and is built as it is.

use std::path::PathBuf;

use serde::Serialize;
use serde_json::json;

use crate::catalog::{Catalog, RunKind};
use crate::container::Engine;
use crate::failure::Failure;
use crate::info::pinned_python;
use crate::init::DEFAULT_PYTHON;
use crate::layout::DEFAULT_WIDTH;
use crate::manifest::Manifest;
use crate::plan::{Plan, dangling, occupied};
use crate::run::{absolute, unconfigured};
use crate::templates::Templates;

/// The file that says how the image is built.
pub const DOCKERFILE: &str = "Dockerfile";
const LOCK_FILE: &str = "uv.lock";
const IMAGE_TEMPLATES: &str = "image";
/// The tag of a project that has no version.
const DEFAULT_VERSION: &str = "latest";
const PYTHON_MAJOR: &str = "3.";

/// What `spakky image` was asked to do.
#[derive(Debug, Clone)]
pub struct ImageOptions {
    pub project: PathBuf,
    /// The image tag; `<project name>:<version>` when it is not given.
    pub tag: Option<String>,
    /// Whether the engine builds the image; otherwise only the files are written.
    pub build: bool,
    /// Whether the built image is pushed to its registry.
    pub push: bool,
}

/// What `spakky image` did.
#[derive(Debug, Serialize)]
pub struct ImageReport {
    /// `[project] name`.
    pub project: Option<String>,
    pub directory: String,
    pub tag: String,
    pub engine: String,
    /// The file the image is built from, relative to `directory`.
    pub dockerfile: &'static str,
    /// The files this run created, relative to `directory`; empty when the
    /// project had its own `Dockerfile`.
    pub files: Vec<String>,
    pub built: bool,
    pub pushed: bool,
}

/// The `Dockerfile` and `.dockerignore` of a project that starts as `run` with
/// `target`, on Python `python` (`3.12`): each as its path and its text.
pub fn files(
    templates: &Templates,
    python: &str,
    run: &RunKind,
    target: &str,
) -> Result<Vec<(String, String)>, Failure> {
    let mut command = run.command_for(target);
    command.extend(run.container.iter().cloned());
    // The exec form of CMD is a JSON array.
    let command = command
        .iter()
        .map(|word| serde_json::Value::from(word.as_str()).to_string())
        .collect::<Vec<_>>()
        .join(", ");
    let context = json!({
        "python": python,
        "command": format!("[{command}]"),
        "port": run.port,
    });
    templates
        .under(IMAGE_TEMPLATES)
        .into_iter()
        .map(|name| {
            Ok((
                Templates::target(&name, IMAGE_TEMPLATES, "", ""),
                templates.render(&name, &context, DEFAULT_WIDTH)?,
            ))
        })
        .collect()
}

/// Write the image files the project lacks and build the image.
pub fn image(
    options: &ImageOptions,
    catalog: &Catalog,
    templates: &Templates,
    engine: &Engine,
) -> Result<ImageReport, Failure> {
    let project = absolute(&options.project)?;
    let manifest = Manifest::read(&project)?;
    let name = manifest.name();
    let tag = match (&options.tag, &name) {
        (Some(tag), _) if tag.trim().is_empty() => {
            return Err(Failure::usage(
                "the image tag is empty: pass --tag <name>:<version>, or leave --tag out",
            ));
        }
        (Some(tag), _) => tag.clone(),
        (None, Some(name)) => format!(
            "{name}:{}",
            manifest
                .version()
                .unwrap_or_else(|| DEFAULT_VERSION.to_owned())
        ),
        (None, None) => {
            return Err(Failure::usage(
                "the project has no name to tag the image with: pass --tag <name>:<version>",
            ));
        }
    };
    let mut plan = Plan::new(&project);
    if dangling(&project.join(DOCKERFILE)) {
        return Err(Failure::failed(format!(
            "{} is a symbolic link to a file that does not exist; nothing is written through it",
            project.join(DOCKERFILE).display()
        )));
    }
    if !occupied(&project.join(DOCKERFILE)) {
        let (Some(kind), Some(target)) = (manifest.run_kind(), manifest.run_target()) else {
            return Err(unconfigured(&project, catalog));
        };
        if options.build && !project.join(LOCK_FILE).is_file() {
            return Err(Failure::failed(format!(
                "{} has no {LOCK_FILE}, which the image installs the dependencies from. \
                 Run `uv lock` first, or pass --no-build to only write the files.",
                project.display()
            )));
        }
        let python = python_of(&manifest);
        for (path, content) in files(templates, &python, catalog.run_kind(&kind)?, &target)? {
            plan.add_if_missing(&path, content);
        }
    }
    plan.write()?;
    if options.build {
        engine.build(&project, &tag)?;
    }
    let pushed = options.build && options.push;
    if pushed {
        engine.push(&project, &tag)?;
    }
    Ok(ImageReport {
        project: name,
        directory: project.display().to_string(),
        tag,
        engine: engine.name().to_owned(),
        dockerfile: DOCKERFILE,
        files: plan.paths(),
        built: options.build,
        pushed,
    })
}

/// The Python version of the image, as `3.<minor>`: the one `.python-version`
/// pins, else the oldest `requires-python` allows, else the default of `spakky init`.
fn python_of(manifest: &Manifest) -> String {
    pinned_python(manifest.directory())
        .as_deref()
        .and_then(minor_version)
        .or_else(|| {
            manifest
                .requires_python()
                .as_deref()
                .and_then(minor_version)
        })
        .unwrap_or_else(|| DEFAULT_PYTHON.to_owned())
}

/// `3.12` of `3.12.4`, `>=3.12` or `cpython-3.12`; None when no `3.<minor>` is written.
fn minor_version(text: &str) -> Option<String> {
    let after = &text[text.find(PYTHON_MAJOR)? + PYTHON_MAJOR.len()..];
    let minor: String = after.chars().take_while(char::is_ascii_digit).collect();
    (!minor.is_empty()).then(|| format!("{PYTHON_MAJOR}{minor}"))
}

impl ImageReport {
    pub fn describe(&self) -> String {
        let mut text = String::new();
        if !self.files.is_empty() {
            text += "Created\n";
            for file in &self.files {
                text += &format!("  {file}\n");
            }
        }
        if self.built {
            text += &format!("Built {} with {}\n", self.tag, self.engine);
        } else {
            text += &format!(
                "Not built. Build with: {} build --tag {} {}\n",
                self.engine, self.tag, self.directory
            );
        }
        if self.pushed {
            text += &format!("Pushed {}\n", self.tag);
        }
        text
    }
}
