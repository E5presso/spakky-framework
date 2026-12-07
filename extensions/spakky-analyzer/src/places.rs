//! What an editor is told about a line: where it leads and what is wrong with it.

use serde::Serialize;

/// A line of a file, relative to the analyzed root.
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord, Hash, Serialize)]
pub struct Place {
    pub path: String,
    /// 1-based line number.
    pub line: u32,
}

impl Place {
    /// Read the `path:line` form the event-flow model stores.
    ///
    /// A text without a line number becomes line 0 of the whole text, which no
    /// line of a file equals.
    pub fn parse(source: &str) -> Self {
        match source.rsplit_once(':') {
            Some((path, line)) => Self {
                path: path.to_owned(),
                line: line.parse().unwrap_or(0),
            },
            None => Self {
                path: source.to_owned(),
                line: 0,
            },
        }
    }
}

/// How an editor marks a finding.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Severity {
    Error,
    Warning,
    Information,
}

impl Severity {
    pub fn name(self) -> &'static str {
        match self {
            Self::Error => "error",
            Self::Warning => "warning",
            Self::Information => "information",
        }
    }
}

/// Another line a finding is about, which an editor links from the finding.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Related {
    pub place: Place,
    pub message: String,
}

/// A problem an editor marks on a line.
#[derive(Clone, Debug)]
pub struct Finding {
    pub place: Place,
    pub severity: Severity,
    pub message: String,
    /// The other lines involved: the candidates of an ambiguous parameter, the other members of a cycle.
    pub related: Vec<Related>,
    /// Pod identifier and parameter name the finding is about; None when it
    /// is not about one constructor parameter.
    pub parameter: Option<(String, String)>,
}

/// What an editor does when a lens is clicked.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum LensAction {
    /// Go to the lens's targets; with no target the lens is text only.
    ShowTargets,
    /// Show the event flow around the lens's line.
    ShowEventFlow,
}

/// A line of text an editor shows above a place, leading to other places.
#[derive(Clone, Debug)]
pub struct Lens {
    pub place: Place,
    pub title: String,
    pub targets: Vec<Place>,
    pub action: LensAction,
}

/// Text an editor inserts at the start of a line, pushing that line down.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Insertion {
    pub place: Place,
    /// Whole lines, each ending with a line break.
    pub text: String,
}
