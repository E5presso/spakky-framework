//! The projects of a workspace and which of them each application is built from.
//!
//! A directory with a `pyproject.toml` is a project, and the service of the
//! files under it. A project that no other project depends on is an
//! application: it starts a container of its own, which holds the pods of the
//! application and of the projects it depends on, and no pod of another
//! application.

use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::Path;

use toml::Table;

use crate::places::TEST_DIRECTORIES;
use crate::source::{HIDDEN_PREFIX, PROJECT_FILE, SKIPPED_DIRECTORIES};

const PROJECT_TABLE: &str = "project";
const NAME_KEY: &str = "name";
const DEPENDENCIES_KEY: &str = "dependencies";
const EXTRAS_KEY: &str = "optional-dependencies";
const DYNAMIC_KEY: &str = "dynamic";

/// The projects under a root, by the path of their directory (`apps/billing`).
#[derive(Debug, Default)]
pub struct Projects {
    /// For every project, itself and the projects it depends on, directly or not.
    built_from: BTreeMap<String, BTreeSet<String>>,
}

impl Projects {
    /// Read every `pyproject.toml` below `root`; the root's own names no service.
    ///
    /// A file whose dependencies cannot be read declares no project, and its
    /// directory is treated like files outside every project: a file that
    /// does not parse, one with no `[project]` table, and one whose table
    /// leaves `dependencies` or `optional-dependencies` to the build backend.
    /// Projects under a test or example directory are skipped too, since they
    /// are built from the applications they exercise.
    pub fn read(root: &Path) -> Self {
        let mut declared: Vec<(String, String, Vec<String>)> = Vec::new();
        Self::collect(root, &mut Vec::new(), &mut declared);
        let service_of: BTreeMap<&str, &str> = declared
            .iter()
            .filter(|(_, name, _)| !name.is_empty())
            .map(|(service, name, _)| (name.as_str(), service.as_str()))
            .collect();
        let direct: BTreeMap<&str, Vec<&str>> = declared
            .iter()
            .map(|(service, _, needs)| {
                let needs = needs
                    .iter()
                    .filter_map(|name| service_of.get(name.as_str()).copied())
                    .collect();
                (service.as_str(), needs)
            })
            .collect();
        let built_from = direct
            .keys()
            .map(|service| {
                let mut reached = BTreeSet::new();
                let mut pending = vec![*service];
                while let Some(next) = pending.pop() {
                    if reached.insert(next.to_owned()) {
                        pending.extend(direct.get(next).into_iter().flatten().copied());
                    }
                }
                ((*service).to_owned(), reached)
            })
            .collect();
        Self { built_from }
    }

    fn collect(
        directory: &Path,
        prefix: &mut Vec<String>,
        declared: &mut Vec<(String, String, Vec<String>)>,
    ) {
        if !prefix.is_empty()
            && let Ok(text) = fs::read_to_string(directory.join(PROJECT_FILE))
            && let Some((name, needs)) = Self::declaration(&text)
        {
            declared.push((prefix.join("/"), name, needs));
        }
        let Ok(entries) = fs::read_dir(directory) else {
            return;
        };
        let mut names: Vec<String> = entries
            .flatten()
            .filter(|entry| entry.path().is_dir())
            .map(|entry| entry.file_name().to_string_lossy().into_owned())
            .filter(|name| {
                !name.starts_with(HIDDEN_PREFIX)
                    && !SKIPPED_DIRECTORIES.contains(&name.as_str())
                    && !TEST_DIRECTORIES.contains(&name.as_str())
            })
            .collect();
        names.sort();
        for name in names {
            let path = directory.join(&name);
            prefix.push(name);
            Self::collect(&path, prefix, declared);
            prefix.pop();
        }
    }

    /// The project's name and the names it depends on, both normalized.
    ///
    /// None when the file does not say what the project depends on.
    fn declaration(text: &str) -> Option<(String, Vec<String>)> {
        let document = text.parse::<Table>().ok()?;
        let project = document.get(PROJECT_TABLE)?.as_table()?;
        let dynamic = project
            .get(DYNAMIC_KEY)
            .and_then(|value| value.as_array())
            .into_iter()
            .flatten()
            .any(|field| {
                [DEPENDENCIES_KEY, EXTRAS_KEY]
                    .map(Some)
                    .contains(&field.as_str())
            });
        if dynamic {
            return None;
        }
        let name = project
            .get(NAME_KEY)
            .and_then(|value| value.as_str())
            .map(Self::normalized)
            .unwrap_or_default();
        let required = project
            .get(DEPENDENCIES_KEY)
            .and_then(|value| value.as_array())
            .into_iter()
            .flatten();
        let extras = project
            .get(EXTRAS_KEY)
            .and_then(|value| value.as_table())
            .into_iter()
            .flat_map(|extras| extras.values())
            .filter_map(|value| value.as_array())
            .flatten();
        let needs = required
            .chain(extras)
            .filter_map(|value| value.as_str())
            .map(Self::required_name)
            .collect();
        Some((name, needs))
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
    fn normalized(name: &str) -> String {
        name.trim()
            .to_ascii_lowercase()
            .split(['-', '_', '.'])
            .filter(|part| !part.is_empty())
            .collect::<Vec<_>>()
            .join("-")
    }

    /// The applications whose containers hold the pods of `service`.
    ///
    /// An application is a project no other project depends on. A service that
    /// is no project, or that no application reaches, gets none.
    pub fn applications_of(&self, service: &str) -> Vec<&str> {
        self.built_from
            .iter()
            .filter(|(application, parts)| {
                parts.contains(service) && self.is_application(application)
            })
            .map(|(application, _)| application.as_str())
            .collect()
    }

    fn is_application(&self, project: &str) -> bool {
        !self
            .built_from
            .iter()
            .any(|(other, parts)| other != project && parts.contains(project))
    }

    /// Whether the container of `application` holds the pods of `service`.
    ///
    /// Files outside every project belong to no application, so every container may hold them.
    pub fn holds(&self, application: &str, service: &str) -> bool {
        match self.built_from.get(application) {
            Some(parts) => parts.contains(service) || !self.built_from.contains_key(service),
            None => true,
        }
    }
}
