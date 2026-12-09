//! `spakky check`: the findings of the pod and event analyses, for a terminal and for CI.
//!
//! The findings are the ones the language server marks in an editor and the
//! ones `spakky pods` lists; this command only prints them and picks the exit code.

use std::path::Path;

use serde::Serialize;
use serde_json::{Map, Value};

use crate::events::EventFlow;
use crate::failure::Failure;
use crate::places::{Finding, Severity};
use crate::pods::PodGraph;
use crate::projects::Projects;
use crate::source::load;
use crate::symbols::SymbolTable;

const POD_SOURCE: &str = "pods";
const EVENT_SOURCE: &str = "events";
/// The root that is left out of the paths a terminal shows.
const CURRENT_DIRECTORY: &str = ".";

/// What `spakky check` found.
#[derive(Debug, Serialize)]
pub struct CheckReport {
    /// The directory that was analyzed, as it was given.
    pub root: String,
    pub diagnostics: Vec<Diagnostic>,
    pub summary: Summary,
}

/// One finding.
#[derive(Debug, Serialize)]
pub struct Diagnostic {
    /// POSIX path relative to `root`.
    pub path: String,
    /// 1-based line.
    pub line: u32,
    /// 1-based column, counted in bytes; 1 when the finding is about the whole line.
    pub column: u32,
    /// `error`, `warning` or `information`.
    pub severity: &'static str,
    /// The analysis that found it: `pods` or `events`.
    pub source: &'static str,
    /// The rule that found it (`missing-pod`); the same whatever `message` says.
    pub code: &'static str,
    /// The names `message` is worded with, by what they are (`type`, `event`, `chain`).
    pub arguments: Map<String, Value>,
    pub message: String,
    /// The other lines the finding is about.
    pub related: Vec<RelatedLine>,
}

#[derive(Debug, Serialize)]
pub struct RelatedLine {
    pub path: String,
    pub line: u32,
    pub message: String,
}

#[derive(Debug, Serialize)]
pub struct Summary {
    /// How many Python files were analyzed.
    pub files: usize,
    pub errors: usize,
    pub warnings: usize,
    pub information: usize,
}

/// Analyze the Python files under `root`.
pub fn check(root: &Path) -> Result<CheckReport, Failure> {
    let modules = load(root, None).map_err(|error| Failure::failed(error.to_string()))?;
    let table = SymbolTable::new(&modules);
    let pods = PodGraph::analyze_within(&table, &Projects::read(root)).findings();
    let events = EventFlow::analyze(&table).findings();
    let mut diagnostics: Vec<Diagnostic> = pods
        .into_iter()
        .map(|finding| Diagnostic::of(finding, POD_SOURCE))
        .chain(
            events
                .into_iter()
                .map(|finding| Diagnostic::of(finding, EVENT_SOURCE)),
        )
        .collect();
    diagnostics.sort_by(|left, right| {
        (&left.path, left.line, left.column, &left.message).cmp(&(
            &right.path,
            right.line,
            right.column,
            &right.message,
        ))
    });
    let count = |severity: Severity| {
        diagnostics
            .iter()
            .filter(|diagnostic| diagnostic.severity == severity.name())
            .count()
    };
    let summary = Summary {
        files: modules.len(),
        errors: count(Severity::Error),
        warnings: count(Severity::Warning),
        information: count(Severity::Information),
    };
    Ok(CheckReport {
        root: root.display().to_string(),
        diagnostics,
        summary,
    })
}

impl Diagnostic {
    fn of(finding: Finding, source: &'static str) -> Self {
        Self {
            path: finding.place.path,
            line: finding.place.line,
            column: finding.column,
            severity: finding.severity.name(),
            source,
            code: finding.code,
            arguments: finding.arguments,
            message: finding.message,
            related: finding
                .related
                .into_iter()
                .map(|related| RelatedLine {
                    path: related.place.path,
                    line: related.place.line,
                    message: related.message,
                })
                .collect(),
        }
    }
}

impl CheckReport {
    /// Whether the check fails: on an error, and with `strict` on a warning too.
    pub fn fails(&self, strict: bool) -> bool {
        self.summary.errors > 0 || (strict && self.summary.warnings > 0)
    }

    /// One `path:line:column: severity: message` line per finding, then the summary.
    ///
    /// Paths start at the root as it was given, so that a terminal can open them.
    pub fn describe(&self) -> String {
        let prefix = if self.root == CURRENT_DIRECTORY {
            String::new()
        } else {
            format!("{}/", self.root.trim_end_matches(['/', '\\']))
        };
        let mut text = String::new();
        for diagnostic in &self.diagnostics {
            text += &format!(
                "{prefix}{}:{}:{}: {}: {}\n",
                diagnostic.path,
                diagnostic.line,
                diagnostic.column,
                diagnostic.severity,
                diagnostic.message
            );
        }
        let summary = &self.summary;
        text += &format!(
            "Checked {}: {}, {}, {} information\n",
            counted(summary.files, "file"),
            counted(summary.errors, "error"),
            counted(summary.warnings, "warning"),
            summary.information,
        );
        text
    }
}

fn counted(count: usize, one: &str) -> String {
    if count == 1 {
        format!("{count} {one}")
    } else {
        format!("{count} {one}s")
    }
}
