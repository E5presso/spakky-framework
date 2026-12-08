//! Which changed files start a program again, and the file watcher that reports them.

use std::collections::BTreeSet;
use std::fs;
use std::path::{Component, Path, PathBuf};
use std::sync::{Arc, Mutex, Weak, mpsc};
use std::thread;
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

/// Whether `relative`, a path below the project, is a directory to start watching when it appears.
///
/// That is a directory directly in the project that [`watches`] accepts: the
/// directories that were there at the start are watched with everything below
/// them, so only a new one at the top is unknown.
pub fn adopts(relative: &Path) -> bool {
    let mut components = relative.components();
    match (components.next(), components.next()) {
        (Some(Component::Normal(name)), None) => name.to_str().is_some_and(watches),
        _ => false,
    }
}

/// The first file below `directory` whose change [`restarts`], as a path below `root`.
fn first_source(root: &Path, directory: &Path) -> Option<PathBuf> {
    let mut entries: Vec<PathBuf> = fs::read_dir(directory)
        .ok()?
        .flatten()
        .map(|entry| entry.path())
        .collect();
    entries.sort();
    entries.iter().find_map(|path| {
        let relative = path.strip_prefix(root).ok()?;
        if path.is_dir() {
            let name = path.file_name()?.to_str()?;
            watches(name).then(|| first_source(root, path)).flatten()
        } else {
            restarts(relative).then(|| relative.to_path_buf())
        }
    })
}

/// A running file watcher; it stops when it is dropped.
pub struct Watcher {
    _inner: Arc<Mutex<RecommendedWatcher>>,
}

impl Watcher {
    /// Call `changed` with the path, relative to `root`, of every changed file that [`restarts`].
    ///
    /// The files directly in `root` and everything below its watched
    /// directories are watched; a directory that is not watched is never
    /// opened, so a large `.venv` costs nothing. A watched directory that is
    /// created in `root` later is watched from then on.
    pub fn start(
        root: &Path,
        changed: impl Fn(PathBuf) + Send + Sync + 'static,
    ) -> Result<Self, Failure> {
        let failure = |error: &dyn std::fmt::Display| {
            Failure::failed(format!("cannot watch {}: {error}", root.display()))
        };
        // The operating system reports resolved paths (`/private/tmp` for `/tmp`).
        let root = root.canonicalize().map_err(|error| failure(&error))?;
        let base = root.clone();
        let started = SystemTime::now();
        let changed = Arc::new(changed);
        let report = Arc::clone(&changed);
        let (appeared, appearing) = mpsc::channel::<PathBuf>();
        let inner = notify::recommended_watcher(move |result: notify::Result<notify::Event>| {
            let Ok(event) = result else {
                return;
            };
            // Reading a file is not a change.
            if event.kind.is_access() {
                return;
            }
            for path in event.paths {
                let Ok(relative) = path.strip_prefix(&base) else {
                    continue;
                };
                if adopts(relative) && path.is_dir() {
                    // The watcher cannot be changed from inside its own callback.
                    // A closed channel means the watcher is being dropped.
                    let _ = appeared.send(path);
                    continue;
                }
                // The operating system may still report what happened just before the watch began.
                let stale = fs::metadata(&path)
                    .and_then(|metadata| metadata.modified())
                    .is_ok_and(|modified| modified < started);
                if !stale && restarts(relative) {
                    report(relative.to_path_buf());
                }
            }
        })
        .map_err(|error| failure(&error))?;
        let inner = Arc::new(Mutex::new(inner));
        let mut watched: BTreeSet<PathBuf> = BTreeSet::new();
        {
            let mut watcher = inner.lock().map_err(|error| failure(&error))?;
            watcher
                .watch(&root, RecursiveMode::NonRecursive)
                .map_err(|error| failure(&error))?;
            for entry in fs::read_dir(&root).map_err(|error| failure(&error))? {
                let entry = entry.map_err(|error| failure(&error))?;
                let name = entry.file_name();
                if entry.path().is_dir() && name.to_str().is_some_and(watches) {
                    watcher
                        .watch(&entry.path(), RecursiveMode::Recursive)
                        .map_err(|error| failure(&error))?;
                    watched.insert(entry.path());
                }
            }
        }
        // The thread ends when the watcher, and with it the sending end, is dropped.
        let weak: Weak<Mutex<RecommendedWatcher>> = Arc::downgrade(&inner);
        thread::spawn(move || {
            for directory in appearing {
                let Some(inner) = weak.upgrade() else {
                    return;
                };
                if !watched.insert(directory.clone()) {
                    continue;
                }
                let added = inner.lock().is_ok_and(|mut watcher| {
                    watcher.watch(&directory, RecursiveMode::Recursive).is_ok()
                });
                if !added {
                    // A directory that is gone again, or cannot be watched, may come back.
                    watched.remove(&directory);
                    continue;
                }
                // What was written into it before the watch began was not reported.
                if let Some(source) = first_source(&root, &directory) {
                    changed(source);
                }
            }
        });
        Ok(Self { _inner: inner })
    }
}
