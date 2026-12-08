//! Which changed files start a program again, and the file watcher that reports them.

use std::fs;
use std::path::{Component, Path, PathBuf};
use std::time::SystemTime;

use notify::{RecommendedWatcher, RecursiveMode, Watcher as _};

use crate::failure::Failure;
use crate::source::{HIDDEN_PREFIX, PROJECT_FILE, SKIPPED_DIRECTORIES};

const SOURCE_EXTENSION: &str = "py";
const LOCK_FILE: &str = "uv.lock";
/// What the name of a file of environment variables starts with (`.env`, `.env.local`).
const ENVIRONMENT_FILE: &str = ".env";

/// Whether a directory called `name` is watched.
///
/// Hidden directories (`.venv`, `.git`, `.pytest_cache`) and the directories
/// of installed or generated code (`__pycache__`, `build`, `dist`) are not.
pub fn watches(name: &str) -> bool {
    !name.starts_with(HIDDEN_PREFIX) && !SKIPPED_DIRECTORIES.contains(&name)
}

/// Whether a change of the file at `relative`, a path below the project, starts the program again.
///
/// Python sources, `pyproject.toml`, `uv.lock` and the `.env` files do,
/// unless they are below a directory that is not watched. Everything else
/// does not: caches, editor swap files, and whatever the program itself writes.
pub fn restarts(relative: &Path) -> bool {
    let mut names: Vec<&str> = Vec::new();
    for component in relative.components() {
        match component {
            Component::Normal(name) => match name.to_str() {
                Some(name) => names.push(name),
                None => return false,
            },
            Component::CurDir => {}
            _ => return false,
        }
    }
    let Some(file) = names.pop() else {
        return false;
    };
    if !names.iter().all(|directory| watches(directory)) {
        return false;
    }
    if file.starts_with(ENVIRONMENT_FILE) {
        return true;
    }
    if file.starts_with(HIDDEN_PREFIX) {
        return false;
    }
    file == PROJECT_FILE
        || file == LOCK_FILE
        || Path::new(file)
            .extension()
            .is_some_and(|extension| extension == SOURCE_EXTENSION)
}

/// A running file watcher; it stops when it is dropped.
pub struct Watcher {
    _inner: RecommendedWatcher,
}

impl Watcher {
    /// Call `changed` with the path, relative to `root`, of every changed file that [`restarts`].
    ///
    /// The files directly in `root` and everything below its watched
    /// directories are watched; a directory that is not watched is never
    /// opened, so a large `.venv` costs nothing.
    pub fn start(root: &Path, changed: impl Fn(PathBuf) + Send + 'static) -> Result<Self, Failure> {
        let failure = |error: &dyn std::fmt::Display| {
            Failure::failed(format!("cannot watch {}: {error}", root.display()))
        };
        // The operating system reports resolved paths (`/private/tmp` for `/tmp`).
        let root = root.canonicalize().map_err(|error| failure(&error))?;
        let base = root.clone();
        let started = SystemTime::now();
        let mut inner =
            notify::recommended_watcher(move |result: notify::Result<notify::Event>| {
                let Ok(event) = result else {
                    return;
                };
                // Reading a file is not a change.
                if event.kind.is_access() {
                    return;
                }
                for path in event.paths {
                    // The operating system may still report what happened just before the watch began.
                    let stale = fs::metadata(&path)
                        .and_then(|metadata| metadata.modified())
                        .is_ok_and(|modified| modified < started);
                    if !stale
                        && let Ok(relative) = path.strip_prefix(&base)
                        && restarts(relative)
                    {
                        changed(relative.to_path_buf());
                    }
                }
            })
            .map_err(|error| failure(&error))?;
        inner
            .watch(&root, RecursiveMode::NonRecursive)
            .map_err(|error| failure(&error))?;
        for entry in fs::read_dir(&root).map_err(|error| failure(&error))? {
            let entry = entry.map_err(|error| failure(&error))?;
            let name = entry.file_name();
            if entry.path().is_dir() && name.to_str().is_some_and(watches) {
                inner
                    .watch(&entry.path(), RecursiveMode::Recursive)
                    .map_err(|error| failure(&error))?;
            }
        }
        Ok(Self { _inner: inner })
    }
}
