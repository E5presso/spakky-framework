//! The container engine command lines: `docker` or `podman`, which build and push images.

use std::ffi::OsString;
use std::path::Path;

use crate::failure::Failure;
use crate::process::Invocation;

/// Environment variable that names the executable to start instead of the engine on `PATH`.
pub const ENGINE_ENVIRONMENT: &str = "SPAKKY_DOCKER";
/// The engines `spakky image --engine` takes; the first is the default.
pub const ENGINES: [&str; 2] = ["docker", "podman"];
const BUILD_COMMAND: &str = "build";
const PUSH_COMMAND: &str = "push";
const TAG_FLAG: &str = "--tag";
/// The build context: the project directory the engine is started in.
const CONTEXT: &str = ".";
const MISSING: &str = "Install it (https://docs.docker.com/get-started/get-docker/ or \
     https://podman.io/), pick the other engine with --engine, or pass --no-build to only \
     write the files.";

/// A container engine.
#[derive(Debug, Clone)]
pub struct Engine {
    name: String,
    program: OsString,
}

impl Engine {
    /// The engine called `name`: `$SPAKKY_DOCKER` when it is set and not empty, otherwise `name` on `PATH`.
    pub fn locate(name: &str) -> Self {
        let program = std::env::var_os(ENGINE_ENVIRONMENT)
            .filter(|value| !value.is_empty())
            .unwrap_or_else(|| OsString::from(name));
        Self {
            name: name.to_owned(),
            program,
        }
    }

    pub fn name(&self) -> &str {
        &self.name
    }

    /// `<engine> build --tag <tag> .` in `project`.
    pub fn build(&self, project: &Path, tag: &str) -> Result<(), Failure> {
        self.start(project, &[BUILD_COMMAND, TAG_FLAG, tag, CONTEXT])
    }

    /// `<engine> push <tag>`.
    pub fn push(&self, project: &Path, tag: &str) -> Result<(), Failure> {
        self.start(project, &[PUSH_COMMAND, tag])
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
            Err(error) => Err(invocation.start_failure(&error, MISSING)),
        }
    }
}
