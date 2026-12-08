//! `spakky run` and `spakky test`: the command lines that start the
//! application of a project and its tests, both through `uv run`.

use std::path::{Path, PathBuf};

use serde::Serialize;

use crate::catalog::{Catalog, Run};
use crate::failure::Failure;
use crate::manifest::{Manifest, RUN_KIND_KEY, RUN_TABLE, RUN_TARGET_KEY, SPAKKY_TABLE};
use crate::process::Invocation;
use crate::source::PROJECT_FILE;
use crate::uv::Uv;

/// The file of environment variables a project is started with when it exists.
pub const DEFAULT_ENV_FILE: &str = ".env";
/// The run kind that takes `--host` and `--port`, and that reloads by itself.
const ASGI_KIND: &str = "asgi";
const HOST_FLAG: &str = "--host";
const PORT_FLAG: &str = "--port";
const RELOAD_FLAG: &str = "--reload";
const TEST_PROGRAM: &str = "pytest";

/// What `spakky run` was asked to do.
#[derive(Debug, Clone, Default)]
pub struct RunOptions {
    pub project: PathBuf,
    /// Used in place of `[tool.spakky.run] kind`.
    pub kind: Option<String>,
    /// Used in place of `[tool.spakky.run] target`.
    pub target: Option<String>,
    pub host: Option<String>,
    pub port: Option<u16>,
    /// The file of environment variables; `.env` of the project when it is not given and exists.
    pub env_file: Option<PathBuf>,
    /// Whether a change of the sources starts the application again.
    pub watch: bool,
    /// Arguments passed on to the application.
    pub arguments: Vec<String>,
}

/// The command line that starts an application; what `spakky run --print --json` prints.
#[derive(Debug, Clone, Serialize, PartialEq, Eq)]
pub struct Launch {
    pub program: String,
    pub args: Vec<String>,
    /// Absolute path of the file `uv` reads environment variables from, if any.
    pub env_file: Option<String>,
    /// `[project] name`.
    pub project: Option<String>,
    /// Absolute path of the project, where the program starts.
    pub directory: String,
    /// The run kind and target the command was made from.
    pub run: Run,
    /// The Python module that is the application's program (`uvicorn`), for a debugger.
    pub module: String,
    /// The arguments of `module`.
    pub module_args: Vec<String>,
    /// Whether `spakky` itself has to watch the sources: the program does not reload by itself.
    #[serde(skip)]
    pub supervised_watch: bool,
}

impl Launch {
    pub fn invocation(&self) -> Invocation {
        Invocation::new(&self.program, self.args.clone(), Path::new(&self.directory))
    }

    /// The directory to watch, when `spakky` is the one that restarts the program.
    pub fn watched(&self) -> Option<&Path> {
        self.supervised_watch.then(|| Path::new(&self.directory))
    }

    /// The command line as one would type it.
    pub fn shown(&self) -> String {
        self.invocation().shown()
    }
}

/// Work out how the application of the project starts.
pub fn launch(options: &RunOptions, catalog: &Catalog, uv: &Uv) -> Result<Launch, Failure> {
    let project = absolute(&options.project)?;
    let manifest = Manifest::read(&project)?;
    let (kind, target) = match (
        options.kind.clone().or_else(|| manifest.run_kind()),
        options.target.clone().or_else(|| manifest.run_target()),
    ) {
        (Some(kind), Some(target)) => (kind, target),
        _ => return Err(unconfigured(&project, catalog)),
    };
    let run = catalog.run_kind(&kind)?;
    let serves = kind == ASGI_KIND;
    if !serves && (options.host.is_some() || options.port.is_some()) {
        return Err(Failure::usage(format!(
            "{HOST_FLAG} and {PORT_FLAG} only apply to the run kind '{ASGI_KIND}'; this project runs as '{kind}'"
        )));
    }
    let mut extra: Vec<String> = Vec::new();
    if let Some(host) = &options.host {
        extra.extend([HOST_FLAG.to_owned(), host.clone()]);
    }
    if let Some(port) = options.port {
        extra.extend([PORT_FLAG.to_owned(), port.to_string()]);
    }
    if serves && options.watch {
        extra.push(RELOAD_FLAG.to_owned());
    }
    extra.extend(options.arguments.iter().cloned());

    let env_file = match &options.env_file {
        Some(file) => {
            let file = absolute(file)?;
            if !file.is_file() {
                return Err(Failure::usage(format!(
                    "the env file {} does not exist",
                    file.display()
                )));
            }
            Some(file)
        }
        None => Some(project.join(DEFAULT_ENV_FILE)).filter(|file| file.is_file()),
    }
    .map(|file| file.display().to_string());

    let mut command = run.command_for(&target);
    command.extend(extra.iter().cloned());
    let mut module_args = run.arguments_for(&target);
    module_args.extend(extra);
    let invocation = uv.run(&project, env_file.as_deref(), &command);
    Ok(Launch {
        program: uv.program(),
        args: invocation.arguments,
        env_file,
        project: manifest.name(),
        directory: project.display().to_string(),
        module: run.module_for(&target),
        run: Run { kind, target },
        module_args,
        supervised_watch: options.watch && !serves,
    })
}

/// `uv run pytest <arguments>` in the project.
pub fn test(project: &Path, arguments: &[String], uv: &Uv) -> Result<Invocation, Failure> {
    let project = absolute(project)?;
    // Fails with what to do when the directory is not a project.
    Manifest::read(&project)?;
    let mut command = vec![TEST_PROGRAM.to_owned()];
    command.extend(arguments.iter().cloned());
    Ok(uv.run(&project, None, &command))
}

/// `path` from the root of the file system, without touching the file system.
pub fn absolute(path: &Path) -> Result<PathBuf, Failure> {
    std::path::absolute(path)
        .map_err(|error| Failure::failed(format!("cannot resolve {}: {error}", path.display())))
}

/// The failure of a project that does not say how it starts.
pub fn unconfigured(project: &Path, catalog: &Catalog) -> Failure {
    let kinds: Vec<&str> = catalog.run.iter().map(|run| run.kind.as_str()).collect();
    let example = catalog.run.first();
    Failure::failed(format!(
        "{} does not say how the application starts. Add to {PROJECT_FILE}:\n\n\
         [tool.{SPAKKY_TABLE}.{RUN_TABLE}]\n\
         {RUN_KIND_KEY} = \"{}\"  # {}\n\
         {RUN_TARGET_KEY} = \"{}\"\n\n\
         or pass --kind and --target.",
        project.join(PROJECT_FILE).display(),
        example.map_or("", |run| run.kind.as_str()),
        kinds.join(", "),
        example.map_or("", |run| run.target.as_str()),
    ))
}
