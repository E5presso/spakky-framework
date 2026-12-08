//! Why a command stopped, and the exit code that says so.

use std::fmt;

use serde_json::{Value, json};

/// Exit code of a command the arguments of which cannot be carried out as given.
pub const USAGE_EXIT_CODE: u8 = 2;
/// Exit code of a command that was understood and then failed.
pub const FAILURE_EXIT_CODE: u8 = 1;

const USAGE_KIND: &str = "usage";
const FAILURE_KIND: &str = "failure";

/// A command that did not finish.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Failure {
    /// The arguments name something that does not exist or leave something out.
    Usage(String),
    /// The work itself failed: a file is in the way, `uv` failed, a file cannot be written.
    Failed(String),
}

impl Failure {
    pub fn usage(message: impl Into<String>) -> Self {
        Self::Usage(message.into())
    }

    pub fn failed(message: impl Into<String>) -> Self {
        Self::Failed(message.into())
    }

    pub fn exit_code(&self) -> u8 {
        match self {
            Self::Usage(_) => USAGE_EXIT_CODE,
            Self::Failed(_) => FAILURE_EXIT_CODE,
        }
    }

    pub fn message(&self) -> &str {
        match self {
            Self::Usage(message) | Self::Failed(message) => message,
        }
    }

    /// What `--json` prints on stdout in place of the result.
    pub fn to_json(&self) -> Value {
        let kind = match self {
            Self::Usage(_) => USAGE_KIND,
            Self::Failed(_) => FAILURE_KIND,
        };
        json!({"error": {"kind": kind, "message": self.message()}})
    }
}

impl fmt::Display for Failure {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(self.message())
    }
}

impl std::error::Error for Failure {}
