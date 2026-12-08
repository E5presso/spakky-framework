//! The files a command is about to create: listed first, checked for
//! collisions, then written, and removed again if writing stops halfway.

use std::fs;
use std::io::Write as _;
use std::path::{Path, PathBuf};

use crate::failure::Failure;

/// One file to create, by its path below the root of the plan.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PlannedFile {
    pub path: String,
    pub content: String,
}

/// The files to create below one directory.
#[derive(Debug)]
pub struct Plan {
    root: PathBuf,
    files: Vec<PlannedFile>,
}

/// What a plan created, so that a later failure can take it back.
#[derive(Debug)]
pub struct Written {
    root: PathBuf,
    root_created: bool,
    files: Vec<PathBuf>,
    directories: Vec<PathBuf>,
}

impl Plan {
    pub fn new(root: &Path) -> Self {
        Self {
            root: root.to_path_buf(),
            files: Vec::new(),
        }
    }

    pub fn root(&self) -> &Path {
        &self.root
    }

    /// Plan a file. A path planned twice keeps the first content.
    pub fn add(&mut self, path: &str, content: String) {
        if !self.files.iter().any(|file| file.path == path) {
            self.files.push(PlannedFile {
                path: path.to_owned(),
                content,
            });
        }
    }

    /// Plan a file only when nothing is at that path yet (`__init__.py` of an existing package).
    pub fn add_if_missing(&mut self, path: &str, content: String) {
        if !occupied(&self.root.join(path)) {
            self.add(path, content);
        }
    }

    /// The planned paths, in the order they were planned.
    pub fn paths(&self) -> Vec<String> {
        self.files.iter().map(|file| file.path.clone()).collect()
    }

    pub fn files(&self) -> &[PlannedFile] {
        &self.files
    }

    /// The planned paths that are taken already, by a file, a directory or a symbolic link.
    pub fn conflicts(&self) -> Vec<String> {
        self.files
            .iter()
            .filter(|file| occupied(&self.root.join(&file.path)))
            .map(|file| file.path.clone())
            .collect()
    }

    /// Refuse a plan that `write` would refuse, without writing anything.
    pub fn check(&self) -> Result<(), Failure> {
        let conflicts = self.conflicts();
        if !conflicts.is_empty() {
            return Err(Failure::failed(format!(
                "refusing to overwrite existing files: {}",
                conflicts.join(", ")
            )));
        }
        if dangling(&self.root) {
            return Err(Failure::failed(format!(
                "{} is a symbolic link to a directory that does not exist; nothing is written through it",
                self.root.display()
            )));
        }
        Ok(())
    }

    /// Create every planned file, or none of them.
    ///
    /// Nothing is written when a planned path exists. When a write fails, the
    /// files and directories created so far are removed before the failure is
    /// returned.
    pub fn write(&self) -> Result<Written, Failure> {
        self.check()?;
        let mut written = Written {
            root: self.root.clone(),
            // A link at the root, even one that leads nowhere, was there before this run.
            root_created: !occupied(&self.root),
            files: Vec::new(),
            directories: Vec::new(),
        };
        for file in &self.files {
            if let Err(failure) =
                Self::create(&self.root.join(&file.path), &file.content, &mut written)
            {
                written.rollback();
                return Err(failure);
            }
        }
        Ok(written)
    }

    fn create(path: &Path, content: &str, written: &mut Written) -> Result<(), Failure> {
        let mut missing: Vec<&Path> = path
            .ancestors()
            .skip(1)
            .take_while(|directory| !directory.as_os_str().is_empty() && !directory.exists())
            .collect();
        missing.reverse();
        for directory in missing {
            fs::create_dir(directory).map_err(|error| {
                Failure::failed(format!("cannot create {}: {error}", directory.display()))
            })?;
            written.directories.push(directory.to_path_buf());
        }
        // `create_new` refuses a path that is taken, a symbolic link included,
        // so nothing is written through a link that appeared after the check.
        fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(path)
            .and_then(|mut file| file.write_all(content.as_bytes()))
            .map_err(|error| {
                Failure::failed(format!("cannot write {}: {error}", path.display()))
            })?;
        written.files.push(path.to_path_buf());
        Ok(())
    }
}

/// Whether something is at `path`: a file, a directory, or a symbolic link, even one that leads nowhere.
///
/// `Path::exists` follows links and calls a link without a target missing;
/// writing to such a path would create the target, outside the directory the
/// plan is for.
pub fn occupied(path: &Path) -> bool {
    fs::symlink_metadata(path).is_ok()
}

/// Whether `path` is a symbolic link whose target is missing.
pub fn dangling(path: &Path) -> bool {
    fs::symlink_metadata(path).is_ok_and(|metadata| metadata.file_type().is_symlink())
        && !path.exists()
}

impl Written {
    /// Remove what the plan created. Directories that hold something else stay.
    ///
    /// When the plan created its root, the whole root goes, with whatever a
    /// later step (`uv`) put inside it, and so do the directories above the
    /// root that the plan had to create (`--dir d1/d2`). What was there before
    /// the plan was written is never removed.
    pub fn rollback(&self) {
        if self.root_created {
            // A root that is already gone needs no removal.
            let _ = fs::remove_dir_all(&self.root);
        }
        for file in &self.files {
            // A file that is already gone needs no removal.
            let _ = fs::remove_file(file);
        }
        for directory in self.directories.iter().rev() {
            // A directory that received other files is not ours to remove.
            let _ = fs::remove_dir(directory);
        }
    }
}
