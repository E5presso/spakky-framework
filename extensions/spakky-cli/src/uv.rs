//! The `uv` command lines. The commands never touch the network themselves:
//! resolving and installing packages, and running the project's Python, is left to `uv`.

use std::ffi::OsString;
use std::path::Path;

use crate::failure::Failure;
use crate::process::Invocation;
use crate::source::PROJECT_FILE;

/// Environment variable that names the `uv` executable to start instead of `uv` on `PATH`.
pub const UV_ENVIRONMENT: &str = "SPAKKY_UV";
const UV_PROGRAM: &str = "uv";
const ADD_COMMAND: &str = "add";
const REMOVE_COMMAND: &str = "remove";
const DEV_FLAG: &str = "--dev";
const RUN_COMMAND: &str = "run";
const ENV_FILE_FLAG: &str = "--env-file";
const VERSION_FLAG: &str = "--version";
/// What to do about a missing `uv` when a command only wanted it to install packages.
const MISSING_FOR_SYNC: &str =
    "Install uv (https://docs.astral.sh/uv/) or pass --no-sync to only write the files.";
/// What to do about a missing `uv` when a command cannot work without it.
pub const MISSING: &str = "Install uv (https://docs.astral.sh/uv/).";
/// Keeps `uv run` from installing anything: tidying only uses what is there.
const NO_SYNC_FLAG: &str = "--no-sync";
const RUFF_PROGRAM: &str = "ruff";
/// Where `uv` keeps the environment of a project, and the variable that moves it.
const ENVIRONMENT_DIRECTORY: &str = ".venv";
const ENVIRONMENT_VARIABLE: &str = "UV_PROJECT_ENVIRONMENT";
const TOOL_TABLE: &str = "tool";
const WORKSPACE_TABLE: &str = "workspace";
const SORT_IMPORTS: [&str; 5] = ["check", "--select", "I", "--fix", "--quiet"];
const FORMAT: [&str; 2] = ["format", "--quiet"];

/// The `uv` executable.
#[derive(Debug, Clone)]
pub struct Uv {
    program: OsString,
}

impl Uv {
    /// `$SPAKKY_UV` when it is set and not empty, otherwise `uv` on `PATH`.
    pub fn locate() -> Self {
        let program = std::env::var_os(UV_ENVIRONMENT)
            .filter(|value| !value.is_empty())
            .unwrap_or_else(|| OsString::from(UV_PROGRAM));
        Self { program }
    }

    /// `uv add [--dev] <packages>` in `project`, which also installs them.
    pub fn add(&self, project: &Path, packages: &[String], dev: bool) -> Result<(), Failure> {
        self.change(project, ADD_COMMAND, packages, dev)
    }

    /// `uv remove <packages>` in `project`.
    pub fn remove(&self, project: &Path, packages: &[String]) -> Result<(), Failure> {
        self.change(project, REMOVE_COMMAND, packages, false)
    }

    /// Sort the imports of `files` and format them with the project's own `ruff`.
    ///
    /// Line breaks and import order depend on how long the names are, so the
    /// templates cannot get them right for every name.
    pub fn tidy(&self, project: &Path, files: &[String]) -> Result<(), Failure> {
        if files.is_empty() {
            return Ok(());
        }
        for step in [SORT_IMPORTS.as_slice(), FORMAT.as_slice()] {
            let mut arguments: Vec<&str> = vec![RUN_COMMAND, NO_SYNC_FLAG, RUFF_PROGRAM];
            arguments.extend(step);
            arguments.extend(files.iter().map(String::as_str));
            self.start(project, &arguments)?;
        }
        Ok(())
    }

    /// Whether `uv run --no-sync` in `project` would find an environment rather than create one.
    ///
    /// `uv` keeps the environment in `.venv` of the project, or of the
    /// workspace root above it, unless `UV_PROJECT_ENVIRONMENT` names another
    /// directory. Without one, `uv run --no-sync` creates an empty `.venv`
    /// before it fails to find the program, which a command that only wanted
    /// to format a file must not leave behind.
    pub fn has_environment(project: &Path) -> bool {
        Self::environment(project).is_some()
    }

    /// The directory of the environment `uv` uses for `project`, when it exists.
    pub fn environment(project: &Path) -> Option<std::path::PathBuf> {
        let configured = std::env::var_os(ENVIRONMENT_VARIABLE).filter(|value| !value.is_empty());
        if let Some(directory) = configured {
            let directory = project.join(directory);
            return directory.is_dir().then_some(directory);
        }
        let own = project.join(ENVIRONMENT_DIRECTORY);
        if own.is_dir() {
            return Some(own);
        }
        let absolute = std::path::absolute(project).unwrap_or_else(|_| project.to_path_buf());
        absolute
            .ancestors()
            .skip(1)
            .find(|ancestor| {
                ancestor.join(ENVIRONMENT_DIRECTORY).is_dir()
                    && std::fs::read_to_string(ancestor.join(PROJECT_FILE))
                        .ok()
                        .and_then(|text| text.parse::<toml::Table>().ok())
                        .and_then(|manifest| {
                            manifest
                                .get(TOOL_TABLE)?
                                .get(UV_PROGRAM)?
                                .get(WORKSPACE_TABLE)
                                .cloned()
                        })
                        .is_some()
            })
            .map(|ancestor| ancestor.join(ENVIRONMENT_DIRECTORY))
    }

    fn change(
        &self,
        project: &Path,
        command: &str,
        packages: &[String],
        dev: bool,
    ) -> Result<(), Failure> {
        if packages.is_empty() {
            return Ok(());
        }
        let mut arguments: Vec<&str> = vec![command];
        if dev {
            arguments.push(DEV_FLAG);
        }
        arguments.extend(packages.iter().map(String::as_str));
        self.start(project, &arguments)
    }

    /// `uv run [--env-file <file>] <command>` in `project`, ready to start.
    ///
    /// `uv` reads the variables of `env_file` into the environment of the command.
    pub fn run(&self, project: &Path, env_file: Option<&str>, command: &[String]) -> Invocation {
        let mut arguments = vec![RUN_COMMAND.to_owned()];
        if let Some(file) = env_file {
            arguments.extend([ENV_FILE_FLAG.to_owned(), file.to_owned()]);
        }
        arguments.extend(command.iter().cloned());
        Invocation::new(&self.program, arguments, project)
    }

    /// The name `uv` is started by.
    pub fn program(&self) -> String {
        self.program.to_string_lossy().into_owned()
    }

    /// What `uv --version` prints after the name (`0.13.3 (Homebrew ...)`); None when `uv` cannot be started.
    pub fn version(&self) -> Option<String> {
        let directory = std::env::current_dir().ok()?;
        let output = Invocation::new(&self.program, vec![VERSION_FLAG.to_owned()], &directory)
            .capture()
            .ok()
            .filter(|output| output.status.success())?;
        let text = String::from_utf8_lossy(&output.stdout);
        let line = text.lines().next()?.trim();
        let version = line.strip_prefix(UV_PROGRAM).unwrap_or(line).trim();
        (!version.is_empty()).then(|| version.to_owned())
    }

    fn start(&self, project: &Path, arguments: &[&str]) -> Result<(), Failure> {
        let invocation = Invocation::new(
            &self.program,
            arguments
                .iter()
                .map(|argument| (*argument).to_owned())
                .collect(),
            project,
        );
        let shown = invocation.shown();
        match invocation.complete() {
            Ok(status) if status.success() => Ok(()),
            Ok(status) => Err(Failure::failed(format!("`{shown}` failed ({status})"))),
            Err(error) => Err(invocation.start_failure(&error, MISSING_FOR_SYNC)),
        }
    }
}
