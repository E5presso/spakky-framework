//! The files under `templates/`, compiled into the executable and rendered with minijinja.

use include_dir::{Dir, DirEntry, include_dir};
use minijinja::syntax::SyntaxConfig;
use minijinja::value::Serde;
use minijinja::{Environment, UndefinedBehavior};
use serde::Serialize;

use crate::failure::Failure;
use crate::layout::fold;

static TEMPLATES: Dir<'static> = include_dir!("$CARGO_MANIFEST_DIR/templates");

/// What a template file name ends with; the written file drops it.
const TEMPLATE_EXTENSION: &str = ".jinja";
/// What the name of the template of a Python file ends with.
const PYTHON_TEMPLATE: &str = ".py.jinja";
/// A path component that starts with this is written with a leading dot (`dot_gitignore`).
const DOT_PREFIX: &str = "dot_";
const PACKAGE_PLACEHOLDER: &str = "__package__";
const NAME_PLACEHOLDER: &str = "__name__";

/// Every template, ready to render.
pub struct Templates {
    environment: Environment<'static>,
}

impl Templates {
    pub fn load() -> Result<Self, Failure> {
        let mut environment = Environment::new();
        environment.set_undefined_behavior(UndefinedBehavior::Strict);
        // Block tags stand on lines of their own and leave no blank line behind.
        let syntax = SyntaxConfig::builder()
            .trim_blocks(true)
            .lstrip_blocks(true)
            .keep_trailing_newline(true)
            .build()
            .map_err(|error| Failure::failed(format!("template syntax is broken: {error}")))?;
        environment.set_syntax(syntax);
        let mut files = Vec::new();
        Self::collect(&TEMPLATES, &mut files);
        for (path, text) in files {
            environment
                .add_template(path, text)
                .map_err(|error| Failure::failed(format!("template {path} is broken: {error}")))?;
        }
        Ok(Self { environment })
    }

    fn collect(directory: &'static Dir<'static>, files: &mut Vec<(&'static str, &'static str)>) {
        for entry in directory.entries() {
            match entry {
                DirEntry::Dir(inner) => Self::collect(inner, files),
                DirEntry::File(file) => {
                    if let (Some(path), Some(text)) = (file.path().to_str(), file.contents_utf8()) {
                        files.push((path, text));
                    }
                }
            }
        }
    }

    /// The templates below `directory` (`init/web`), by name, sorted.
    pub fn under(&self, directory: &str) -> Vec<String> {
        let prefix = format!("{directory}/");
        let mut names: Vec<String> = self
            .environment
            .templates()
            .map(|(name, _)| name)
            .filter(|name| name.starts_with(&prefix))
            .map(str::to_owned)
            .collect();
        names.sort();
        names
    }

    /// The text of the template `name`. A Python file is laid out for lines of `width` columns.
    pub fn render(
        &self,
        name: &str,
        context: &impl Serialize,
        width: usize,
    ) -> Result<String, Failure> {
        let text = self
            .environment
            .get_template(name)
            .and_then(|template| template.render(Serde(context)))
            .map_err(|error| Failure::failed(format!("cannot render {name}: {error:#}")))?;
        Ok(if name.ends_with(PYTHON_TEMPLATE) {
            fold(&text, width)
        } else {
            text
        })
    }

    /// Where the template `name` below `directory` is written, relative to the output root.
    ///
    /// `init/web/src/__package__/main.py.jinja` below `init/web` with package
    /// `shop` is `src/shop/main.py`, and `dot_gitignore.jinja` is `.gitignore`.
    pub fn target(name: &str, directory: &str, package: &str, file_stem: &str) -> String {
        let relative = name
            .strip_prefix(directory)
            .unwrap_or(name)
            .trim_start_matches('/');
        let relative = relative
            .strip_suffix(TEMPLATE_EXTENSION)
            .unwrap_or(relative);
        relative
            .split('/')
            .map(|part| {
                let part = part
                    .replace(PACKAGE_PLACEHOLDER, package)
                    .replace(NAME_PLACEHOLDER, file_stem);
                match part.strip_prefix(DOT_PREFIX) {
                    Some(rest) => format!(".{rest}"),
                    None => part,
                }
            })
            .collect::<Vec<_>>()
            .join("/")
    }
}
