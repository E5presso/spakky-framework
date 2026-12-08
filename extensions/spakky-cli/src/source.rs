//! Stage 1: read the source tree into parsed modules.

use std::fmt;
use std::fs;
use std::path::{Path, PathBuf};

use rayon::prelude::*;
use ruff_python_ast::ModModule;
use ruff_python_parser::parse_module;
use ruff_text_size::{TextRange, TextSize};

const SHARED_SERVICE: &str = "(shared)";
const PACKAGE_FILE: &str = "__init__";
const SOURCE_EXTENSION: &str = "py";
/// File that makes a directory a project of its own.
pub(crate) const PROJECT_FILE: &str = "pyproject.toml";
pub(crate) const HIDDEN_PREFIX: char = '.';
/// Directories that hold installed or generated code, not the project's own.
pub(crate) const SKIPPED_DIRECTORIES: [&str; 5] =
    ["venv", "node_modules", "__pycache__", "build", "dist"];

/// One parsed `*.py` file.
pub struct Module {
    /// Dotted module name relative to the analyzed root; a package's `__init__` is the package.
    pub name: String,
    /// Dotted name relative imports of this module start from.
    pub package: String,
    pub service: String,
    /// POSIX path relative to the analyzed root.
    pub path: String,
    pub text: String,
    pub ast: ModModule,
    line_starts: Vec<u32>,
}

impl Module {
    /// Return the 1-based line that holds the byte offset.
    pub fn line(&self, offset: TextSize) -> u32 {
        let offset = u32::from(offset);
        self.line_starts.partition_point(|start| *start <= offset) as u32
    }

    /// Return the byte offset of the position within its line.
    pub fn column(&self, offset: TextSize) -> u32 {
        let line = self.line(offset) as usize;
        u32::from(offset) - self.line_starts[line - 1]
    }

    /// Return the position within its line in UTF-16 code units, as an editor counts columns.
    pub fn utf16_column(&self, offset: TextSize) -> u32 {
        let line = self.line(offset) as usize;
        let start = self.line_starts[line - 1] as usize;
        self.text[start..usize::from(offset)].encode_utf16().count() as u32
    }

    /// Return the source text a node covers.
    pub fn text_of(&self, range: TextRange) -> &str {
        &self.text[range]
    }
}

/// Why the source tree could not be read.
#[derive(Debug)]
pub enum LoadError {
    /// The path to analyze is not an existing directory.
    NotADirectory(PathBuf),
    /// A file or directory could not be read.
    Unreadable(PathBuf, std::io::Error),
    /// A file does not parse.
    Syntax { path: String, message: String },
}

impl fmt::Display for LoadError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::NotADirectory(path) => {
                write!(
                    formatter,
                    "source directory does not exist: {}",
                    path.display()
                )
            }
            Self::Unreadable(path, error) => {
                write!(formatter, "cannot read {}: {error}", path.display())
            }
            Self::Syntax { path, message } => write!(formatter, "{path}: {message}"),
        }
    }
}

impl std::error::Error for LoadError {}

/// Parse every `*.py` file under `root`, in the order of their paths.
///
/// The service of a file is the nearest directory between it and `root` that
/// holds a `pyproject.toml`, written as its path under `root` (`apps/billing`).
/// A file with no such directory belongs to the first directory under `root`.
/// `service` names one for every file instead.
pub fn load(root: &Path, service: Option<&str>) -> Result<Vec<Module>, LoadError> {
    if !root.is_dir() {
        return Err(LoadError::NotADirectory(root.to_path_buf()));
    }
    let mut files: Vec<SourceFile> = Vec::new();
    collect(root, &mut Vec::new(), 0, &mut files)?;
    files.sort_by(|left, right| left.parts.cmp(&right.parts));
    files
        .par_iter()
        .map(|file| parse(root, file, service))
        .collect()
}

/// One `*.py` file found under the root.
struct SourceFile {
    /// Names from the root down to the file.
    parts: Vec<String>,
    /// How many leading names lead to the nearest project directory; 0 when there is none.
    project: usize,
}

fn collect(
    directory: &Path,
    prefix: &mut Vec<String>,
    project: usize,
    files: &mut Vec<SourceFile>,
) -> Result<(), LoadError> {
    let unreadable = |error| LoadError::Unreadable(directory.to_path_buf(), error);
    // The root's own pyproject.toml names the whole workspace, which tells no service apart.
    let project = if !prefix.is_empty() && directory.join(PROJECT_FILE).is_file() {
        prefix.len()
    } else {
        project
    };
    for entry in fs::read_dir(directory).map_err(unreadable)? {
        let entry = entry.map_err(unreadable)?;
        let name = entry.file_name().to_string_lossy().into_owned();
        let path = entry.path();
        if path.is_dir() {
            if name.starts_with(HIDDEN_PREFIX) || SKIPPED_DIRECTORIES.contains(&name.as_str()) {
                continue;
            }
            prefix.push(name);
            collect(&path, prefix, project, files)?;
            prefix.pop();
        } else if path
            .extension()
            .is_some_and(|extension| extension == SOURCE_EXTENSION)
        {
            let mut parts = prefix.clone();
            parts.push(name);
            files.push(SourceFile { parts, project });
        }
    }
    Ok(())
}

fn parse(root: &Path, file: &SourceFile, service: Option<&str>) -> Result<Module, LoadError> {
    let parts = &file.parts;
    let path = parts.join("/");
    let absolute = parts
        .iter()
        .fold(root.to_path_buf(), |path, part| path.join(part));
    let text = fs::read_to_string(&absolute)
        .map_err(|error| LoadError::Unreadable(absolute.clone(), error))?;
    let parsed = parse_module(&text).map_err(|error| LoadError::Syntax {
        path: path.clone(),
        message: error.to_string(),
    })?;
    let mut names: Vec<&str> = parts.iter().map(String::as_str).collect();
    let stem = names.pop().unwrap_or_default();
    let stem = stem.strip_suffix(".py").unwrap_or(stem);
    let package = names.join(".");
    let name = if stem == PACKAGE_FILE {
        package.clone()
    } else {
        names.push(stem);
        names.join(".")
    };
    let mut line_starts = vec![0];
    line_starts.extend(
        text.bytes()
            .enumerate()
            .filter(|(_, byte)| *byte == b'\n')
            .map(|(index, _)| index as u32 + 1),
    );
    Ok(Module {
        name,
        package,
        service: service.map(str::to_owned).unwrap_or_else(|| {
            if file.project > 0 {
                parts[..file.project].join("/")
            } else if parts.len() > 1 {
                parts[0].clone()
            } else {
                SHARED_SERVICE.to_owned()
            }
        }),
        path,
        text,
        ast: parsed.into_syntax(),
        line_starts,
    })
}
