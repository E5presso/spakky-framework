//! The one place that starts `uv`. The scaffolding commands never touch the
//! network themselves: resolving and installing packages is left to `uv`.

use std::ffi::OsString;
use std::io::{self, ErrorKind};
use std::path::Path;
use std::process::{Command, Stdio};

use crate::failure::Failure;

/// Environment variable that names the `uv` executable to start instead of `uv` on `PATH`.
pub const UV_ENVIRONMENT: &str = "SPAKKY_UV";
const UV_PROGRAM: &str = "uv";
const ADD_COMMAND: &str = "add";
const REMOVE_COMMAND: &str = "remove";
const DEV_FLAG: &str = "--dev";
const RUN_COMMAND: &str = "run";
/// Keeps `uv run` from installing anything: tidying only uses what is there.
const NO_SYNC_FLAG: &str = "--no-sync";
const RUFF_PROGRAM: &str = "ruff";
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

    fn start(&self, project: &Path, arguments: &[&str]) -> Result<(), Failure> {
        // uv's own output goes to stderr so that `--json` keeps stdout to itself.
        let status = Command::new(&self.program)
            .args(arguments)
            .current_dir(project)
            .stdin(Stdio::null())
            .stdout(Stdio::from(io::stderr()))
            .status();
        let shown = format!("{} {}", self.program.to_string_lossy(), arguments.join(" "));
        match status {
            Ok(status) if status.success() => Ok(()),
            Ok(status) => Err(Failure::failed(format!("`{shown}` failed ({status})"))),
            Err(error) if error.kind() == ErrorKind::NotFound => Err(Failure::failed(format!(
                "`{}` was not found. Install uv (https://docs.astral.sh/uv/) or pass --no-sync \
                 to only write the files.",
                self.program.to_string_lossy()
            ))),
            Err(error) => Err(Failure::failed(format!("cannot start `{shown}`: {error}"))),
        }
    }
}
