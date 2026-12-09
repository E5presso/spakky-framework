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
const LINE_FEED: &str = "\n";
const CARRIAGE_RETURN_LINE_FEED: &str = "\r\n";

/// The text of an `.env.example`.
pub struct EnvFile;

impl EnvFile {
    /// The block of one package, or nothing when it reads no variable.
    ///
    /// Required variables, and those the catalog marks `set`, are set; the
    /// others are commented out and show their default.
    pub fn block(package: &Package) -> String {
        if package.env.is_empty() {
            return String::new();
        }
        let mut lines = vec![format!("{BLOCK_START}{}", package.package)];
        lines.extend(
            package
                .env_note
                .iter()
                .flat_map(|note| &note.en)
                .map(|note| format!("{COMMENT}{note}").trim_end().to_owned()),
        );
        lines.extend(package.env.iter().map(Self::line));
        lines.push(format!("{BLOCK_END}{}", package.package));
        lines.join("\n") + "\n"
    }

    fn line(variable: &EnvironmentVariable) -> String {
        let assignment = format!("{}={}", variable.name, Self::quoted(&variable.example));
        if variable.required || variable.set {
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
    ///
    /// The block is written with the line ending the file uses, so a file
    /// with `\r\n` keeps one kind of line ending.
    pub fn with(text: &str, package: &Package) -> String {
        let block = Self::block(package);
        if block.is_empty() || Self::has(text, &package.package) {
            return text.to_owned();
        }
        let ending = Self::line_ending(text);
        let mut result = text.to_owned();
        if !result.is_empty() && !result.ends_with('\n') {
            result.push_str(ending);
        }
        if !result.is_empty() && !result.ends_with(&ending.repeat(2)) {
            result.push_str(ending);
        }
        result + &block.replace(LINE_FEED, ending)
    }

    /// `text` without the block of the distribution `package`, and the blank line before it.
    ///
    /// The block is cut out only when both of its markers are there, the end
    /// after the start; everything else stays byte for byte. A text without
    /// the block, or with a start marker that is never closed, is returned as it is.
    pub fn without(text: &str, package: &str) -> String {
        let start = format!("{BLOCK_START}{package}");
        let end = format!("{BLOCK_END}{package}");
        // Each line with the byte offset it starts at, line ending included.
        let mut lines: Vec<(usize, &str)> = Vec::new();
        let mut offset = 0;
        for line in text.split_inclusive(LINE_FEED) {
            lines.push((offset, line));
            offset += line.len();
        }
        let Some(first) = lines.iter().position(|(_, line)| line.trim_end() == start) else {
            return text.to_owned();
        };
        let Some(last) = lines[first..]
            .iter()
            .position(|(_, line)| line.trim_end() == end)
            .map(|at| first + at)
        else {
            return text.to_owned();
        };
        let blank_before = first > 0 && lines[first - 1].1.trim_end().is_empty();
        let from = lines[if blank_before { first - 1 } else { first }].0;
        let until = lines[last].0 + lines[last].1.len();
        format!("{}{}", &text[..from], &text[until..])
    }

    /// The line ending `text` uses: `\r\n` when its first line ends with it.
    fn line_ending(text: &str) -> &'static str {
        match text.split_once(LINE_FEED) {
            Some((first, _)) if first.ends_with('\r') => CARRIAGE_RETURN_LINE_FEED,
            _ => LINE_FEED,
        }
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
