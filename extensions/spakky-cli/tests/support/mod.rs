//! A temporary directory and the built `spakky` executable, for tests that run commands.

// Each test file uses a different part of this module.
#![allow(dead_code)]

use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Output};
use std::sync::atomic::{AtomicUsize, Ordering};

use serde_json::Value;

use spakky_cli::listing::{CACHE_ENVIRONMENT, OFFLINE_ENVIRONMENT, URL_ENVIRONMENT};

static SCRATCHES: AtomicUsize = AtomicUsize::new(0);
/// A cache directory no test creates, so no cached plugin list is found.
const NO_CACHE: &str = ".no-plugin-list-cache";

/// A directory that is removed when the test ends.
pub struct Scratch {
    pub root: PathBuf,
}

impl Scratch {
    pub fn new(label: &str) -> Self {
        let number = SCRATCHES.fetch_add(1, Ordering::SeqCst);
        let root = std::env::temp_dir().join(format!(
            "spakky-cli-{label}-{}-{number}",
            std::process::id()
        ));
        fs::create_dir_all(&root).expect("create the scratch directory");
        Self {
            root: root.canonicalize().expect("resolve the scratch directory"),
        }
    }

    pub fn path(&self, relative: &str) -> PathBuf {
        self.root.join(relative)
    }

    pub fn read(&self, relative: &str) -> String {
        fs::read_to_string(self.path(relative))
            .unwrap_or_else(|error| panic!("read {relative}: {error}"))
    }

    pub fn write(&self, relative: &str, text: &str) {
        let path = self.path(relative);
        fs::create_dir_all(path.parent().expect("a file has a parent"))
            .expect("create the parent directory");
        fs::write(path, text).expect("write the file");
    }

    /// Run `spakky` in this directory with no terminal on stdin.
    pub fn spakky(&self, arguments: &[&str]) -> Output {
        self.spakky_with(arguments, &[])
    }

    /// Run `spakky` in this directory with extra environment variables.
    ///
    /// The command stays off the network and away from the cache of whoever
    /// runs the tests, unless `environment` says otherwise.
    pub fn spakky_with(&self, arguments: &[&str], environment: &[(&str, &Path)]) -> Output {
        let mut command = Command::new(env!("CARGO_BIN_EXE_spakky"));
        command
            .args(arguments)
            .current_dir(&self.root)
            .env(OFFLINE_ENVIRONMENT, "1")
            .env(CACHE_ENVIRONMENT, self.path(NO_CACHE))
            .env_remove(URL_ENVIRONMENT)
            .stdin(std::process::Stdio::null());
        for (name, value) in environment {
            command.env(name, value);
        }
        command.output().expect("run spakky")
    }

    /// An executable that records its arguments in `uv.log`, one call per line, and exits with `code`.
    #[cfg(unix)]
    pub fn fake_uv(&self, code: i32) -> PathBuf {
        use std::os::unix::fs::PermissionsExt;

        let path = self.path(&format!("fake-uv-{code}.sh"));
        let log = self.path("uv.log");
        fs::write(
            &path,
            format!(
                "#!/bin/sh\necho \"$@\" >> '{}'\nexit {code}\n",
                log.display()
            ),
        )
        .expect("write the fake uv");
        fs::set_permissions(&path, fs::Permissions::from_mode(0o755)).expect("make it executable");
        path
    }
}

impl Scratch {
    /// An executable called `name` that records its arguments in `<name>.log`,
    /// one call per line, and exits with `code`.
    #[cfg(unix)]
    pub fn fake(&self, name: &str, code: i32) -> PathBuf {
        let log = self.path(&format!("{name}.log"));
        self.script(
            name,
            &format!("echo \"$@\" >> '{}'\nexit {code}\n", log.display()),
        )
    }

    /// An executable called `name` that runs the shell commands of `body`.
    #[cfg(unix)]
    pub fn script(&self, name: &str, body: &str) -> PathBuf {
        use std::os::unix::fs::PermissionsExt;

        let path = self.path(&format!("fake-{name}.sh"));
        fs::write(&path, format!("#!/bin/sh\n{body}")).expect("write the fake executable");
        fs::set_permissions(&path, fs::Permissions::from_mode(0o755)).expect("make it executable");
        path
    }
}

impl Drop for Scratch {
    fn drop(&mut self) {
        // A directory that is already gone needs no removal.
        let _ = fs::remove_dir_all(&self.root);
    }
}

pub fn stdout(output: &Output) -> String {
    String::from_utf8_lossy(&output.stdout).into_owned()
}

pub fn stderr(output: &Output) -> String {
    String::from_utf8_lossy(&output.stderr).into_owned()
}

/// The JSON a command printed on stdout.
pub fn json(output: &Output) -> Value {
    serde_json::from_slice(&output.stdout)
        .unwrap_or_else(|error| panic!("stdout is not JSON ({error}): {}", stdout(output)))
}

/// The strings of a JSON array.
pub fn strings(value: &Value) -> Vec<&str> {
    value
        .as_array()
        .expect("an array")
        .iter()
        .map(|item| item.as_str().expect("a string"))
        .collect()
}
