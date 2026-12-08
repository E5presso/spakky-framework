//! What an editor is told about a line: where it leads and what is wrong with it.

use serde::Serialize;
use serde_json::{Map, Value};

/// A line of a file, relative to the analyzed root.
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord, Hash, Serialize)]
pub struct Place {
    pub path: String,
    /// 1-based line number.
    pub line: u32,
}

/// Directories whose files assemble their own containers: tests and runnable examples.
pub(crate) const TEST_DIRECTORIES: [&str; 3] = ["tests", "test", "examples"];
const TEST_FILE_PREFIX: &str = "test_";
const TEST_FILE_SUFFIX: &str = "_test.py";
const TEST_SUPPORT_FILE: &str = "conftest.py";
/// Directory of a project's own code in the `src` layout; tests are kept beside it.
const SOURCE_DIRECTORY: &str = "src";

impl Place {
    /// Whether the file is test or example code rather than the application's own.
    ///
    /// A test registers the fakes it needs into a container of its own, so a
    /// pod declared there is never a candidate for application code.
    /// A file under a `tests`, `test` or `examples` directory is one. So is a
    /// `conftest.py`, and a file named `test_*.py` or `*_test.py` unless it is
    /// under a `src` directory: there the name describes what the code does.
    pub fn is_test_code(&self) -> bool {
        let mut parts: Vec<&str> = self.path.split('/').collect();
        let file = parts.pop().unwrap_or_default();
        if parts.iter().any(|part| TEST_DIRECTORIES.contains(part)) {
            return true;
        }
        // `src/` 아래의 `send_channel_test.py`는 이름에 test가 든 애플리케이션 코드다.
        let named_as_test = file.starts_with(TEST_FILE_PREFIX) || file.ends_with(TEST_FILE_SUFFIX);
        file == TEST_SUPPORT_FILE || (named_as_test && !parts.contains(&SOURCE_DIRECTORY))
    }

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

/// The rules of the pod analysis, as `spakky check --json` names them.
pub const AMBIGUOUS_INJECTION: &str = "ambiguous-injection";
pub const MISSING_POD: &str = "missing-pod";
pub const POD_CYCLE: &str = "pod-cycle";
/// The rules of the event analysis.
pub const EVENT_CYCLE: &str = "event-cycle";
pub const UNREADABLE_EMISSION: &str = "unreadable-emission";
pub const NO_RECEIVER: &str = "no-receiver";
pub const NO_FAULT_HANDLER: &str = "no-fault-handler";
/// Every rule a finding can come from.
pub const RULES: [&str; 7] = [
    AMBIGUOUS_INJECTION,
    MISSING_POD,
    POD_CYCLE,
    EVENT_CYCLE,
    UNREADABLE_EMISSION,
    NO_RECEIVER,
    NO_FAULT_HANDLER,
];

/// The arguments of a finding: each name with its value.
pub fn arguments<const N: usize>(pairs: [(&str, Value); N]) -> Map<String, Value> {
    pairs
        .into_iter()
        .map(|(name, value)| (name.to_owned(), value))
        .collect()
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
    /// 1-based column, counted in bytes, the finding starts at; 1 when it is about the whole line.
    pub column: u32,
    pub severity: Severity,
    /// Which rule found it (`missing-pod`); the same in every wording of `message`.
    pub code: &'static str,
    /// The names `message` is worded with, by what they are (`type`, `event`, `chain`).
    pub arguments: Map<String, Value>,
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

/// Text an editor writes inside a line, after a constructor parameter.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Hint {
    /// Line the hint is written in.
    pub place: Place,
    /// UTF-16 column the hint is written at.
    pub column: u32,
    pub label: String,
    /// Declaration the label leads to; None when no single pod is injected.
    pub target: Option<Place>,
    /// Markdown shown when the pointer rests on the hint.
    pub tooltip: String,
}
