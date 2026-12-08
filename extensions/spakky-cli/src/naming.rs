//! The spellings of one name: `PlaceOrder`, `place_order`, `place-order`.

use heck::{ToKebabCase, ToSnakeCase, ToUpperCamelCase};

use crate::failure::Failure;

/// Words that cannot name a Python module or class.
const PYTHON_KEYWORDS: [&str; 35] = [
    "False", "None", "True", "and", "as", "assert", "async", "await", "break", "class", "continue",
    "def", "del", "elif", "else", "except", "finally", "for", "from", "global", "if", "import",
    "in", "is", "lambda", "nonlocal", "not", "or", "pass", "raise", "return", "try", "while",
    "with", "yield",
];

/// A name given in any of the three spellings.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Name {
    /// Class spelling (`PlaceOrder`).
    pub pascal: String,
    /// Module and file spelling (`place_order`).
    pub snake: String,
    /// Command line spelling (`place-order`).
    pub kebab: String,
}

impl Name {
    /// Read `PlaceOrder`, `place_order` or `place-order` as the name of a class and its module.
    ///
    /// Fails when the text is not spelled as a name (see [`Name::spelled`]),
    /// or when its class spelling or its module spelling is a Python keyword:
    /// `none` would be written as `class None`, `import` as `import.py`.
    pub fn parse(text: &str) -> Result<Self, Failure> {
        Self::spelled(text)?.importable()
    }

    /// Read `PlaceOrder`, `place_order` or `place-order` without asking what it will name.
    ///
    /// Fails when the text is empty, starts with a digit, or holds a
    /// character other than letters, digits and the separators. A keyword
    /// passes: `None` is a fine start of `NoneController`.
    pub fn spelled(text: &str) -> Result<Self, Failure> {
        let trimmed = text.trim();
        let allowed = trimmed
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, '_' | '-'));
        let pascal = trimmed.to_upper_camel_case();
        let starts_with_letter = pascal
            .chars()
            .next()
            .is_some_and(|c| c.is_ascii_alphabetic());
        if !allowed || !starts_with_letter {
            return Err(Failure::usage(format!(
                "'{text}' is not a valid name: use letters, digits, '_' or '-', starting with a letter"
            )));
        }
        Ok(Self {
            kebab: trimmed.to_kebab_case(),
            snake: trimmed.to_snake_case(),
            pascal,
        })
    }

    /// The name, when it can be both a class (`pascal`) and a module (`snake`).
    pub fn importable(self) -> Result<Self, Failure> {
        for spelling in [&self.pascal, &self.snake] {
            if PYTHON_KEYWORDS.contains(&spelling.as_str()) {
                return Err(Failure::usage(format!(
                    "'{}' cannot be used as a name: `{spelling}` is a Python keyword",
                    self.pascal
                )));
            }
        }
        Ok(self)
    }

    /// The name with `suffix` at its end, added only when it is not there yet.
    ///
    /// `Order` with `Controller` is `OrderController`; so is `OrderController`.
    pub fn with_suffix(&self, suffix: &str) -> Result<Self, Failure> {
        if suffix.is_empty() || self.pascal.ends_with(suffix) {
            return Ok(self.clone());
        }
        Self::spelled(&format!("{}{suffix}", self.pascal))
    }

    /// The name without `suffix` at its end (`Order` of `OrderController`).
    ///
    /// A name that is nothing but the suffix stays as it is.
    pub fn without_suffix(&self, suffix: &str) -> Result<Self, Failure> {
        match self.pascal.strip_suffix(suffix) {
            Some(stem) if !suffix.is_empty() && !stem.is_empty() => Self::spelled(stem),
            _ => Ok(self.clone()),
        }
    }

    /// Whether `text` can name a Python package: lowercase letters, digits and `_`.
    pub fn is_package(text: &str) -> bool {
        let mut characters = text.chars();
        let starts = characters
            .next()
            .is_some_and(|c| c.is_ascii_lowercase() || c == '_');
        starts
            && characters.all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == '_')
            && !PYTHON_KEYWORDS.contains(&text)
    }
}
