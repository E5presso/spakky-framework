//! The `pyproject.toml` of a project: its `[tool.spakky]` table and its
//! dependencies, edited in place so that comments and layout stay.

use std::collections::BTreeSet;
use std::fs;
use std::path::{Path, PathBuf};

use toml_edit::{Array, DocumentMut, Item, Value};

use crate::failure::Failure;
use crate::source::PROJECT_FILE;

const PROJECT_TABLE: &str = "project";
const DEPENDENCIES_KEY: &str = "dependencies";
const TOOL_TABLE: &str = "tool";
const RUFF_TABLE: &str = "ruff";
const LINE_LENGTH_KEY: &str = "line-length";
/// The table of `pyproject.toml` the `spakky` commands read.
pub const SPAKKY_TABLE: &str = "spakky";
/// `[tool.spakky] package`: the Python package under `src/` that holds the application.
pub const PACKAGE_KEY: &str = "package";
const LOCK_FILE: &str = "uv.lock";
const LOCK_PACKAGES: &str = "package";
const NAME_KEY: &str = "name";
const SOURCE_DIRECTORY: &str = "src";
const VERSION_KEY: &str = "version";
const REQUIRES_PYTHON_KEY: &str = "requires-python";
const GROUPS_TABLE: &str = "dependency-groups";
/// `[tool.spakky.run]`: how the application starts.
pub const RUN_TABLE: &str = "run";
pub const RUN_KIND_KEY: &str = "kind";
pub const RUN_TARGET_KEY: &str = "target";
/// What separates a requirement from its environment marker.
const MARKER_SEPARATOR: char = ';';
const EXTRAS_OPENING: char = '[';
const EXTRAS_CLOSING: char = ']';
const LINE_FEED: char = '\n';

/// A project's `pyproject.toml`.
#[derive(Debug)]
pub struct Manifest {
    directory: PathBuf,
    original: String,
    document: DocumentMut,
}

impl Manifest {
    /// Read `pyproject.toml` in `directory`.
    pub fn read(directory: &Path) -> Result<Self, Failure> {
        let path = directory.join(PROJECT_FILE);
        let original = fs::read_to_string(&path).map_err(|error| {
            Failure::failed(format!(
                "{} is not a Python project: cannot read {PROJECT_FILE} ({error}). \
                 Run the command in a project or pass --project <dir>.",
                directory.display()
            ))
        })?;
        let document = original.parse::<DocumentMut>().map_err(|error| {
            Failure::failed(format!("cannot parse {}: {error}", path.display()))
        })?;
        Ok(Self {
            directory: directory.to_path_buf(),
            original,
            document,
        })
    }

    pub fn directory(&self) -> &Path {
        &self.directory
    }

    /// The application package: `[tool.spakky] package`.
    pub fn package(&self) -> Result<String, Failure> {
        self.document
            .get(TOOL_TABLE)
            .and_then(|tool| tool.get(SPAKKY_TABLE))
            .and_then(|spakky| spakky.get(PACKAGE_KEY))
            .and_then(Item::as_str)
            .map(str::to_owned)
            .ok_or_else(|| {
                Failure::failed(format!(
                    "{} does not say which package holds the application. Add to {PROJECT_FILE}:\n\n\
                     [tool.{SPAKKY_TABLE}]\n{PACKAGE_KEY} = \"<package under {SOURCE_DIRECTORY}/>\"",
                    self.directory.join(PROJECT_FILE).display()
                ))
            })
    }

    /// The line width the project formats to: `[tool.ruff] line-length`, if it is set.
    pub fn line_width(&self) -> Option<usize> {
        self.document
            .get(TOOL_TABLE)
            .and_then(|tool| tool.get(RUFF_TABLE))
            .and_then(|ruff| ruff.get(LINE_LENGTH_KEY))
            .and_then(Item::as_integer)
            .and_then(|width| usize::try_from(width).ok())
    }

    /// The distributions the project has: those it requires and those `uv.lock` pins.
    ///
    /// Names are normalized as package indexes compare them.
    pub fn distributions(&self) -> BTreeSet<String> {
        let mut names: BTreeSet<String> = self
            .requirements()
            .into_iter()
            .flatten()
            .filter_map(Value::as_str)
            .map(Self::required_name)
            .collect();
        let locked = fs::read_to_string(self.directory.join(LOCK_FILE))
            .ok()
            .and_then(|text| text.parse::<toml::Table>().ok());
        if let Some(lock) = locked {
            names.extend(
                lock.get(LOCK_PACKAGES)
                    .and_then(toml::Value::as_array)
                    .into_iter()
                    .flatten()
                    .filter_map(|package| package.get(NAME_KEY))
                    .filter_map(toml::Value::as_str)
                    .map(Self::normalized),
            );
        }
        names
    }

    /// Whether `[project] dependencies` requires `distribution` itself.
    pub fn requires(&self, distribution: &str) -> bool {
        let wanted = Self::normalized(distribution);
        self.requirements()
            .into_iter()
            .flatten()
            .filter_map(Value::as_str)
            .any(|requirement| Self::required_name(requirement) == wanted)
    }

    /// `[project] name`.
    /// `[project] name` of the project in `directory`; None when the directory
    /// has no readable `pyproject.toml` or the file gives no name.
    pub fn name_of(directory: &Path) -> Option<String> {
        Self::read(directory)
            .ok()
            .and_then(|manifest| manifest.name())
    }

    pub fn name(&self) -> Option<String> {
        self.project_text(NAME_KEY)
    }

    /// `[project] version`.
    pub fn version(&self) -> Option<String> {
        self.project_text(VERSION_KEY)
    }

    /// `[project] requires-python` (`>=3.12`).
    pub fn requires_python(&self) -> Option<String> {
        self.project_text(REQUIRES_PYTHON_KEY)
    }

    fn project_text(&self, key: &str) -> Option<String> {
        self.document
            .get(PROJECT_TABLE)?
            .get(key)?
            .as_str()
            .map(str::to_owned)
    }

    /// `[tool.spakky.run] kind`.
    pub fn run_kind(&self) -> Option<String> {
        self.run_text(RUN_KIND_KEY)
    }

    /// `[tool.spakky.run] target`.
    pub fn run_target(&self) -> Option<String> {
        self.run_text(RUN_TARGET_KEY)
    }

    fn run_text(&self, key: &str) -> Option<String> {
        self.document
            .get(TOOL_TABLE)?
            .get(SPAKKY_TABLE)?
            .get(RUN_TABLE)?
            .get(key)?
            .as_str()
            .map(str::to_owned)
    }

    /// The distributions `uv.lock` pins, with their versions; None when there is no readable lock.
    ///
    /// Names are normalized as package indexes compare them.
    pub fn locked(&self) -> Option<Vec<(String, String)>> {
        let lock = fs::read_to_string(self.directory.join(LOCK_FILE))
            .ok()?
            .parse::<toml::Table>()
            .ok()?;
        let packages = lock.get(LOCK_PACKAGES)?.as_array()?;
        Some(
            packages
                .iter()
                .filter_map(|package| {
                    let name = package.get(NAME_KEY)?.as_str()?;
                    let version = package
                        .get(VERSION_KEY)
                        .and_then(toml::Value::as_str)
                        .unwrap_or_default();
                    Some((Self::normalized(name), version.to_owned()))
                })
                .collect(),
        )
    }

    /// The distributions `pyproject.toml` requires, each with the version it asks for.
    ///
    /// `[project] dependencies` first, then every group of `[dependency-groups]`;
    /// a distribution named twice is listed once. The version is what follows
    /// the name (`>=16.0.0`), empty when the requirement has none.
    pub fn required(&self) -> Vec<(String, String)> {
        let groups = self
            .document
            .get(GROUPS_TABLE)
            .and_then(Item::as_table_like)
            .into_iter()
            .flat_map(|groups| groups.iter())
            .filter_map(|(_, group)| group.as_array());
        let mut found: Vec<(String, String)> = Vec::new();
        for requirement in self
            .requirements()
            .into_iter()
            .chain(groups)
            .flatten()
            .filter_map(Value::as_str)
        {
            let name = Self::required_name(requirement);
            if !found.iter().any(|(known, _)| *known == name) {
                found.push((name, Self::required_version(requirement)));
            }
        }
        found
    }

    /// What a requirement asks of the version (`>=1` of `spakky-data[x]>=1; python_version > "3"`).
    fn required_version(requirement: &str) -> String {
        let requirement = requirement
            .split_once(MARKER_SEPARATOR)
            .map_or(requirement, |(before, _)| before)
            .trim();
        let after_name = requirement
            .find(|c: char| !(c.is_ascii_alphanumeric() || matches!(c, '-' | '_' | '.')))
            .map_or("", |at| &requirement[at..]);
        let after_extras = match after_name.trim_start().strip_prefix(EXTRAS_OPENING) {
            Some(extras) => extras
                .split_once(EXTRAS_CLOSING)
                .map_or("", |(_, after)| after),
            None => after_name,
        };
        after_extras.trim().to_owned()
    }

    fn requirements(&self) -> Option<&Array> {
        self.document
            .get(PROJECT_TABLE)?
            .get(DEPENDENCIES_KEY)?
            .as_array()
    }

    /// Require `distribution` with no version bound. False when it is required already.
    pub fn add(&mut self, distribution: &str) -> Result<bool, Failure> {
        if self.requires(distribution) {
            return Ok(false);
        }
        let array = self.requirements_mut()?;
        Self::push(array, distribution);
        Ok(true)
    }

    /// Stop requiring `distribution`. False when it was not required.
    pub fn remove(&mut self, distribution: &str) -> Result<bool, Failure> {
        let wanted = Self::normalized(distribution);
        let array = self.requirements_mut()?;
        let found = array
            .iter()
            .position(|value| value.as_str().map(Self::required_name).as_ref() == Some(&wanted));
        match found {
            Some(index) => {
                Self::take(array, index);
                Ok(true)
            }
            None => Ok(false),
        }
    }

    fn requirements_mut(&mut self) -> Result<&mut Array, Failure> {
        let broken = || {
            Failure::failed(format!(
                "{PROJECT_FILE} has no [{PROJECT_TABLE}] table with a `{DEPENDENCIES_KEY}` array"
            ))
        };
        let project = self
            .document
            .get_mut(PROJECT_TABLE)
            .and_then(Item::as_table_like_mut)
            .ok_or_else(broken)?;
        if project.get(DEPENDENCIES_KEY).is_none() {
            project.insert(DEPENDENCIES_KEY, Item::Value(Value::Array(Array::new())));
        }
        project
            .get_mut(DEPENDENCIES_KEY)
            .and_then(Item::as_array_mut)
            .ok_or_else(broken)
    }

    /// Remove the element at `index` with the comments that are about it, and no other.
    ///
    /// `toml_edit` keeps what is written between two elements in front of the
    /// second one, so the comment at the end of a line belongs to the element
    /// of the next line. Taking an element out as it is would drop the comment
    /// of the line before it and keep its own. What goes with the element is
    /// the comment at the end of its line and the comment lines directly
    /// above it; comment lines that a blank line separates from it stay.
    fn take(array: &mut Array, index: usize) {
        let text = |raw: Option<&toml_edit::RawString>| {
            raw.and_then(toml_edit::RawString::as_str)
                .unwrap_or_default()
                .to_owned()
        };
        let Some(element) = array.get(index) else {
            return;
        };
        let before = text(element.decor().prefix());
        let suffix = text(element.decor().suffix());
        let last = index + 1 == array.len();
        let following = match array.get(index + 1) {
            Some(next) => text(next.decor().prefix()),
            None => text(Some(array.trailing())),
        };
        let after = format!("{suffix}{following}");
        // What follows the element on its own line is its comment; the rest is about what comes next.
        let rest_after = after.find(LINE_FEED).map(|at| &after[at..]);
        let joined = match (before.find(LINE_FEED), rest_after) {
            (Some(at), Some(rest)) => {
                format!("{}{}{rest}", &before[..at], Self::detached(&before[at..]))
            }
            (Some(at), None) => {
                let indentation = before.rfind(LINE_FEED).map_or("", |at| &before[at..]);
                format!(
                    "{}{}{indentation}",
                    &before[..at],
                    Self::detached(&before[at..])
                )
            }
            (None, Some(rest)) => format!("{before}{rest}"),
            (None, None) if last => following,
            (None, None) => before,
        };
        array.remove(index);
        match array.get_mut(index) {
            Some(next) => next.decor_mut().set_prefix(joined),
            None => array.set_trailing(joined),
        }
        if array.is_empty() {
            array.set_trailing_comma(false);
        }
    }

    /// The lines above an element that are not about it: everything up to the last blank line.
    ///
    /// `lines` is what is written from the end of the previous line to the
    /// element: a line break, comment lines, and the indentation of the element.
    fn detached(lines: &str) -> &str {
        // The line break right above the element counts: a blank line there
        // detaches everything above it, comments included.
        let above = lines.rfind(LINE_FEED).map_or(lines, |at| &lines[..=at]);
        let mut kept = 0;
        let mut offset = 0;
        for line in above.split_inclusive(LINE_FEED) {
            offset += line.len();
            // The first line break ends the line before; a blank line comes after it.
            // The line break that follows the kept lines is the blank line itself.
            if line.trim().is_empty() && offset > line.len() {
                kept = offset - line.len();
            }
        }
        &above[..kept]
    }

    /// Append to an array the way its last element is written: on a line of
    /// its own when the array is spread over lines, inline otherwise.
    fn push(array: &mut Array, text: &str) {
        let last_prefix = array
            .iter()
            .last()
            .and_then(|value| value.decor().prefix())
            .and_then(|prefix| prefix.as_str())
            .map(str::to_owned);
        let indentation = match last_prefix {
            Some(prefix) => prefix.rfind('\n').map(|at| prefix[at..].to_owned()),
            None if array.is_empty() => Some("\n    ".to_owned()),
            None => None,
        };
        let Some(indentation) = indentation else {
            array.push(text);
            return;
        };
        // `"a"\n]` keeps its line break in the suffix of the last element.
        if let Some(last) = array.iter_mut().last() {
            let suffix = last.decor().suffix().and_then(|suffix| suffix.as_str());
            if suffix.is_some_and(|suffix| suffix.contains('\n')) {
                last.decor_mut().set_suffix("");
            }
        }
        // A comment after the last comma (`"a",  # why`) stays on the line of `"a"`.
        let comment = array
            .trailing()
            .as_str()
            .unwrap_or_default()
            .trim_end()
            .to_owned();
        let mut value = Value::from(text);
        value
            .decor_mut()
            .set_prefix(format!("{comment}{indentation}"));
        array.push_formatted(value);
        array.set_trailing_comma(true);
        array.set_trailing("\n");
    }

    /// Write the edited file. Nothing is written when nothing changed.
    pub fn save(&self) -> Result<(), Failure> {
        let text = self.document.to_string();
        if text == self.original {
            return Ok(());
        }
        self.write(&text)
    }

    /// Put the file back as it was read.
    pub fn restore(&self) -> Result<(), Failure> {
        self.write(&self.original)
    }

    fn write(&self, text: &str) -> Result<(), Failure> {
        let path = self.directory.join(PROJECT_FILE);
        fs::write(&path, text)
            .map_err(|error| Failure::failed(format!("cannot write {}: {error}", path.display())))
    }

    /// The distribution name a requirement starts with (`spakky-data` of `spakky-data[x]>=1; ...`).
    fn required_name(requirement: &str) -> String {
        let requirement = requirement.trim_start();
        let end = requirement
            .find(|c: char| !(c.is_ascii_alphanumeric() || matches!(c, '-' | '_' | '.')))
            .unwrap_or(requirement.len());
        Self::normalized(&requirement[..end])
    }

    /// Compare names as package indexes do: lowercase, with `-`, `_` and `.` alike.
    pub fn normalized(name: &str) -> String {
        name.trim()
            .to_ascii_lowercase()
            .split(['-', '_', '.'])
            .filter(|part| !part.is_empty())
            .collect::<Vec<_>>()
            .join("-")
    }
}
