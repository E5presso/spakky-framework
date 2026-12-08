//! Line layout of the rendered Python files.
//!
//! The templates write every import, signature and class header whose length
//! depends on a name with one item per line. [`fold`] joins the ones that fit
//! within the line width, which is how `ruff format` lays them out.

/// Line width of `ruff format` unless the project sets `[tool.ruff] line-length`.
pub const DEFAULT_WIDTH: usize = 88;

/// What a statement that [`fold`] joins starts with.
const IMPORT: &str = "from ";
const FOLDED: [&str; 4] = [IMPORT, "def ", "async def ", "class "];
const INDENT: &str = "    ";
const OPENING: char = '(';
const CLOSING: char = ')';
const SEPARATOR: char = ',';

/// Join every import, signature and class header written with one item per
/// line that fits within `width` columns on one line.
///
/// `from shop.bootstrap import (` / `    create_application,` / `)` becomes
/// `from shop.bootstrap import create_application`. A statement that does not
/// fit stays as written.
pub fn fold(text: &str, width: usize) -> String {
    let lines: Vec<&str> = text.split('\n').collect();
    let mut folded: Vec<String> = Vec::with_capacity(lines.len());
    let mut at = 0;
    while at < lines.len() {
        match joined(&lines[at..]) {
            Some((line, taken)) if line.chars().count() <= width => {
                folded.push(line);
                at += taken;
            }
            _ => {
                folded.push(lines[at].to_owned());
                at += 1;
            }
        }
    }
    folded.join("\n")
}

/// The statement that starts at the first of `lines` on one line, and how many lines it takes.
fn joined(lines: &[&str]) -> Option<(String, usize)> {
    let first = lines.first()?;
    let statement = first.trim_start();
    let indent = &first[..first.len() - statement.len()];
    if !statement.ends_with(OPENING) || !FOLDED.iter().any(|start| statement.starts_with(start)) {
        return None;
    }
    let inner = format!("{indent}{INDENT}");
    let mut items: Vec<&str> = Vec::new();
    for line in &lines[1..] {
        match line.strip_prefix(&inner) {
            Some(item) if !item.starts_with(' ') && item.ends_with(SEPARATOR) => {
                items.push(&item[..item.len() - SEPARATOR.len_utf8()]);
            }
            _ => break,
        }
    }
    let last = lines.get(items.len() + 1)?.strip_prefix(indent)?;
    if items.is_empty() || !last.starts_with(CLOSING) {
        return None;
    }
    let items_on_one_line = items.join(", ");
    let line = if statement.starts_with(IMPORT) {
        // An import that fits on one line has no parentheses.
        let opened = &first[..first.len() - OPENING.len_utf8()];
        let closed = &last[CLOSING.len_utf8()..];
        format!("{opened}{items_on_one_line}{closed}")
    } else {
        format!("{first}{items_on_one_line}{last}")
    };
    Some((line, items.len() + 2))
}
