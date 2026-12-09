//! The environment variables a package reads, taken from its settings classes.
//!
//! A settings class is a class whose body gives `SettingsConfigDict` an
//! `env_prefix`. Each annotated field that is not a `ClassVar` is the variable
//! `<env_prefix><FIELD>`, required when the field has no default. The sources
//! are parsed, never imported. `scripts/lib/plugin_catalog.py` reads the same
//! thing for the built-in list, and `tests/catalog.rs` holds the two together.

use std::collections::BTreeMap;
use std::fs;
use std::path::Path;

use ruff_python_ast::{Expr, ModModule, Stmt, StmtClassDef};
use ruff_python_parser::parse_module;

const PYTHON_EXTENSION: &str = "py";
const SETTINGS_BASE: &str = "BaseSettings";
const SETTINGS_CONFIG: &str = "SettingsConfigDict";
const PREFIX_KEYWORD: &str = "env_prefix";
const FIELD: &str = "Field";
const DEFAULT_KEYWORDS: [&str; 2] = ["default", "default_factory"];
const CLASS_VARIABLE: &str = "ClassVar";
/// Python files of one package that are searched; a package is far smaller.
const MAX_FILES: usize = 2000;

/// What the settings classes below a directory read.
#[derive(Debug, Default, PartialEq, Eq)]
pub struct Settings {
    /// Variable name to whether the package fails to start without it.
    pub variables: BTreeMap<String, bool>,
    /// `BaseSettings` classes whose `env_prefix` could not be read, so their fields are missing above.
    pub unread: Vec<String>,
}

impl Settings {
    /// Read the settings classes of the `*.py` files below `directory`.
    ///
    /// A file that does not parse is skipped.
    pub fn read(directory: &Path) -> Self {
        let mut modules = Vec::new();
        Self::parse_below(directory, &mut modules);
        let constants = Self::string_constants(&modules);
        let mut settings = Self::default();
        for statement in modules.iter().flat_map(|module| &module.body) {
            let Stmt::ClassDef(class) = statement else {
                continue;
            };
            let Some(prefix) = Self::env_prefix(class, &constants) else {
                if class
                    .bases()
                    .iter()
                    .any(|base| Self::name_of(base) == Some(SETTINGS_BASE))
                {
                    settings.unread.push(class.name.to_string());
                }
                continue;
            };
            for statement in &class.body {
                let Stmt::AnnAssign(field) = statement else {
                    continue;
                };
                let class_variable = match field.annotation.as_ref() {
                    Expr::Subscript(subscript) => {
                        Self::name_of(&subscript.value) == Some(CLASS_VARIABLE)
                    }
                    other => Self::name_of(other) == Some(CLASS_VARIABLE),
                };
                if let (false, Expr::Name(name)) = (class_variable, field.target.as_ref()) {
                    settings.variables.insert(
                        format!("{prefix}{}", name.id.to_ascii_uppercase()),
                        Self::is_required(field.value.as_deref()),
                    );
                }
            }
        }
        settings
    }

    fn parse_below(directory: &Path, modules: &mut Vec<ModModule>) {
        let mut entries: Vec<_> = fs::read_dir(directory)
            .into_iter()
            .flatten()
            .flatten()
            .map(|entry| entry.path())
            .collect();
        entries.sort();
        for path in entries {
            if modules.len() >= MAX_FILES {
                return;
            }
            if path.is_dir() && !path.is_symlink() {
                Self::parse_below(&path, modules);
            } else if path
                .extension()
                .is_some_and(|extension| extension == PYTHON_EXTENSION)
                && let Ok(text) = fs::read_to_string(&path)
                && let Ok(parsed) = parse_module(&text)
            {
                modules.push(parsed.into_syntax());
            }
        }
    }

    fn name_of(expression: &Expr) -> Option<&str> {
        match expression {
            Expr::Name(name) => Some(name.id.as_str()),
            Expr::Attribute(attribute) => Some(attribute.attr.as_str()),
            _ => None,
        }
    }

    /// The module-level `NAME = "text"` constants.
    fn string_constants(modules: &[ModModule]) -> BTreeMap<String, String> {
        let mut constants = BTreeMap::new();
        for statement in modules.iter().flat_map(|module| &module.body) {
            let (target, value) = match statement {
                Stmt::Assign(assign) => (assign.targets.first(), Some(assign.value.as_ref())),
                Stmt::AnnAssign(assign) => (Some(assign.target.as_ref()), assign.value.as_deref()),
                _ => continue,
            };
            if let (Some(Expr::Name(name)), Some(Expr::StringLiteral(literal))) = (target, value) {
                constants.insert(name.id.to_string(), literal.value.to_str().to_owned());
            }
        }
        constants
    }

    /// The `env_prefix` a class gives `SettingsConfigDict` in its body, as a literal or a module constant.
    fn env_prefix(class: &StmtClassDef, constants: &BTreeMap<String, String>) -> Option<String> {
        class.body.iter().find_map(|statement| {
            let value = match statement {
                Stmt::Assign(assign) => Some(assign.value.as_ref()),
                Stmt::AnnAssign(assign) => assign.value.as_deref(),
                _ => None,
            };
            let Some(Expr::Call(call)) = value else {
                return None;
            };
            if Self::name_of(&call.func) != Some(SETTINGS_CONFIG) {
                return None;
            }
            match &call.arguments.find_keyword(PREFIX_KEYWORD)?.value {
                Expr::StringLiteral(literal) => Some(literal.value.to_str().to_owned()),
                other => constants.get(Self::name_of(other)?).cloned(),
            }
        })
    }

    /// Whether a field declared with this value has to be given: there is no
    /// value, or the value is `Field(...)` without a default.
    fn is_required(value: Option<&Expr>) -> bool {
        match value {
            None => true,
            Some(Expr::Call(call)) if Self::name_of(&call.func) == Some(FIELD) => {
                let positional = call.arguments.args.first();
                let default = DEFAULT_KEYWORDS
                    .iter()
                    .any(|keyword| call.arguments.find_keyword(keyword).is_some());
                !default && positional.is_none_or(|first| matches!(first, Expr::EllipsisLiteral(_)))
            }
            Some(_) => false,
        }
    }
}
