//! The `.env.example` of a project: one marked block of variables per package.

use crate::catalog::{EnvironmentVariable, Package};

/// File that lists the environment variables of the chosen packages.
pub const ENV_EXAMPLE_FILE: &str = ".env.example";
const BLOCK_START: &str = "# >>> ";
const BLOCK_END: &str = "# <<< ";
const COMMENT: &str = "# ";
const EXPORT: &str = "export ";
const ASSIGNMENT: char = '=';
const QUOTES: [char; 2] = ['"', '\''];
/// What starts a comment after a value that is not quoted.
const INLINE_COMMENT: &str = " #";

/// The text of an `.env.example`.
pub struct EnvFile;

impl EnvFile {
    /// The block of one package, or nothing when it reads no variable.
    ///
    /// Required variables are set; the others are commented out and show their default.
    pub fn block(package: &Package) -> String {
        if package.env.is_empty() {
            return String::new();
        }
        let mut lines = vec![format!("{BLOCK_START}{}", package.package)];
        lines.extend(package.env.iter().map(Self::line));
        lines.push(format!("{BLOCK_END}{}", package.package));
        lines.join("\n") + "\n"
    }

    fn line(variable: &EnvironmentVariable) -> String {
        let assignment = format!("{}={}", variable.name, Self::quoted(&variable.example));
        if variable.required {
            assignment
        } else {
            format!("{COMMENT}{assignment}")
        }
    }

    /// Quote a value that a shell or dotenv reader would split or expand.
    fn quoted(value: &str) -> String {
        let plain = value
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || "_-./:@+,%".contains(c));
        if plain {
            value.to_owned()
        } else if value.contains('"') {
            format!("'{value}'")
        } else {
            format!("\"{value}\"")
        }
    }

    /// `text` with the block of `package` at its end; unchanged when the block is there.
    pub fn with(text: &str, package: &Package) -> String {
        let block = Self::block(package);
        if block.is_empty() || Self::has(text, &package.package) {
            return text.to_owned();
        }
        let mut result = text.to_owned();
        if !result.is_empty() && !result.ends_with('\n') {
            result.push('\n');
        }
        if !result.is_empty() && !result.ends_with("\n\n") {
            result.push('\n');
        }
        result + &block
    }

    /// `text` without the block of the distribution `package`, and the blank line before it.
    pub fn without(text: &str, package: &str) -> String {
        let start = format!("{BLOCK_START}{package}");
        let end = format!("{BLOCK_END}{package}");
        let mut kept: Vec<&str> = Vec::new();
        let mut inside = false;
        for line in text.lines() {
            if !inside && line.trim_end() == start {
                inside = true;
                if kept.last().is_some_and(|previous| previous.is_empty()) {
                    kept.pop();
                }
            } else if inside && line.trim_end() == end {
                inside = false;
            } else if !inside {
                kept.push(line);
            }
        }
        if kept.is_empty() {
            return String::new();
        }
        kept.join("\n") + "\n"
    }

    /// The variables a dotenv text sets, in the order they are written.
    ///
    /// Reads `NAME=value` lines, with `export ` allowed in front, quotes
    /// around the value removed, and comments and blank lines skipped.
    pub fn values(text: &str) -> Vec<(String, String)> {
        text.lines()
            .filter_map(|line| {
                let line = line.trim();
                let line = line.strip_prefix(EXPORT).map_or(line, str::trim_start);
                if line.starts_with(COMMENT.trim_end()) {
                    return None;
                }
                let (name, value) = line.split_once(ASSIGNMENT)?;
                let name = name.trim();
                if name.is_empty() {
                    return None;
                }
                Some((name.to_owned(), Self::unquoted(value.trim()).to_owned()))
            })
            .collect()
    }

    /// A value without its quotes, or without the comment that follows it.
    fn unquoted(value: &str) -> &str {
        for quote in QUOTES {
            if let Some(inner) = value.strip_prefix(quote)
                && let Some(end) = inner.find(quote)
            {
                return &inner[..end];
            }
        }
        value
            .split_once(INLINE_COMMENT)
            .map_or(value, |(before, _)| before.trim_end())
    }

    fn has(text: &str, package: &str) -> bool {
        let start = format!("{BLOCK_START}{package}");
        text.lines().any(|line| line.trim_end() == start)
    }
}
