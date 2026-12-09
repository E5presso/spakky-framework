//! Words of the catalog, written in English and in Korean.
//!
//! The command line has no language setting: its own output is English, and
//! `--json` carries every language, for an editor to pick the one it shows.

use serde::{Deserialize, Serialize};

/// One text in the languages it is written in.
///
/// Everything this command line ships has both languages. A plugin from
/// elsewhere may only have English, and may write its text as a plain string.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(from = "Written<String>")]
pub struct Text {
    pub en: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub ko: Option<String>,
}

/// Lines of text in the languages they are written in.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(from = "Written<Vec<String>>")]
pub struct Lines {
    pub en: Vec<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub ko: Option<Vec<String>>,
}

/// How a text is written in a file: by language, or as English alone.
#[derive(Deserialize)]
#[serde(untagged)]
enum Written<T> {
    English(T),
    ByLanguage { en: T, ko: Option<T> },
}

impl Text {
    /// A text that only exists in English.
    pub fn english(text: impl Into<String>) -> Self {
        Self {
            en: text.into(),
            ko: None,
        }
    }

    /// The text in every language it has.
    pub fn all(&self) -> impl Iterator<Item = &str> {
        std::iter::once(self.en.as_str()).chain(self.ko.as_deref())
    }
}

impl Lines {
    /// The lines of every language.
    pub fn all(&self) -> impl Iterator<Item = &str> {
        self.en
            .iter()
            .chain(self.ko.iter().flatten())
            .map(String::as_str)
    }
}

impl From<Written<String>> for Text {
    fn from(written: Written<String>) -> Self {
        match written {
            Written::ByLanguage { en, ko } => Self { en, ko },
            Written::English(en) => Self { en, ko: None },
        }
    }
}

impl From<Written<Vec<String>>> for Lines {
    fn from(written: Written<Vec<String>>) -> Self {
        match written {
            Written::ByLanguage { en, ko } => Self { en, ko },
            Written::English(en) => Self { en, ko: None },
        }
    }
}

impl std::fmt::Display for Text {
    /// The English text: what the command line prints.
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        formatter.write_str(&self.en)
    }
}
