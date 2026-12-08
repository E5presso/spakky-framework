//! The built-in catalog against the workspace it describes.

use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::{Path, PathBuf};

use ruff_python_ast::{Expr, ModModule, Stmt, StmtClassDef};
use ruff_python_parser::parse_module;
use spakky_cli::catalog::{Catalog, FRAMEWORK, Package};
use spakky_cli::templates::Templates;

fn repository() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("../..")
}

/// The distribution names of the workspace members under `directory/` (`plugins`, `core`).
fn members(directory: &str) -> BTreeSet<String> {
    let text = fs::read_to_string(repository().join("pyproject.toml")).expect("read the workspace");
    let document: toml::Table = text.parse().expect("parse the workspace");
    document["tool"]["uv"]["workspace"]["members"]
        .as_array()
        .expect("workspace members")
        .iter()
        .filter_map(|member| member.as_str())
        .filter_map(|member| member.strip_prefix(&format!("{directory}/")))
        .map(str::to_owned)
        .collect()
}

/// The parsed `*.py` files below `directory`.
fn python_modules(directory: &Path, modules: &mut Vec<ModModule>) {
    for entry in fs::read_dir(directory).into_iter().flatten().flatten() {
        let path = entry.path();
        if path.is_dir() {
            python_modules(&path, modules);
        } else if path.extension().is_some_and(|extension| extension == "py") {
            let text = fs::read_to_string(&path).expect("read a source file");
            let parsed =
                parse_module(&text).unwrap_or_else(|error| panic!("{}: {error}", path.display()));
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

/// The module-level `NAME = "text"` constants of `modules`.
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

/// The `env_prefix` a settings class gives `SettingsConfigDict` in its body; None for other classes.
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
        if name_of(&call.func) != Some("SettingsConfigDict") {
            return None;
        }
        let prefix = call.arguments.find_keyword("env_prefix")?;
        Some(match &prefix.value {
            Expr::StringLiteral(literal) => literal.value.to_str().to_owned(),
            other => {
                let constant = name_of(other).expect("env_prefix is a literal or a constant");
                constants
                    .get(constant)
                    .unwrap_or_else(|| panic!("{}: no constant {constant}", class.name))
                    .clone()
            }
        })
    })
}

/// Whether a field declared with this value has to be given: there is no
/// value, or the value is `Field(...)` without a default.
fn is_required(value: Option<&Expr>) -> bool {
    match value {
        None => true,
        Some(Expr::Call(call)) if name_of(&call.func) == Some("Field") => {
            let positional = call.arguments.args.first();
            let default = ["default", "default_factory"]
                .iter()
                .any(|keyword| call.arguments.find_keyword(keyword).is_some());
            !default && positional.is_none_or(|first| matches!(first, Expr::EllipsisLiteral(_)))
        }
        Some(_) => false,
    }
}

/// The environment variables the settings classes of a package read, each
/// with whether it is required: `<env_prefix><FIELD>` for every annotated
/// field that is not a `ClassVar`.
fn settings_variables(source: &Path) -> BTreeMap<String, bool> {
    let mut modules = Vec::new();
    python_modules(source, &mut modules);
    let constants = string_constants(&modules);
    let mut variables = BTreeMap::new();
    for statement in modules.iter().flat_map(|module| &module.body) {
        let Stmt::ClassDef(class) = statement else {
            continue;
        };
        let settings = class
            .bases()
            .iter()
            .any(|base| name_of(base) == Some("BaseSettings"));
        let Some(prefix) = env_prefix(class, &constants) else {
            assert!(
                !settings,
                "{}: a BaseSettings class without an env_prefix this test can read",
                class.name
            );
            continue;
        };
        for statement in &class.body {
            let Stmt::AnnAssign(field) = statement else {
                continue;
            };
            let class_variable = match field.annotation.as_ref() {
                Expr::Subscript(subscript) => name_of(&subscript.value) == Some("ClassVar"),
                other => name_of(other) == Some("ClassVar"),
            };
            if let (false, Expr::Name(name)) = (class_variable, field.target.as_ref()) {
                variables.insert(
                    format!("{prefix}{}", name.id.to_ascii_uppercase()),
                    is_required(field.value.as_deref()),
                );
            }
        }
    }
    variables
}

#[test]
fn plugins_expect_every_workspace_plugin_and_no_other() {
    let catalog = Catalog::load().expect("load the catalog");
    let listed: BTreeSet<String> = catalog.plugins.iter().map(|p| p.package.clone()).collect();

    assert_eq!(listed, members("plugins"));
    assert_eq!(
        listed.len(),
        catalog.plugins.len(),
        "a plugin is listed twice"
    );
}

#[test]
fn core_expect_every_workspace_core_package_but_the_framework_itself() {
    let catalog = Catalog::load().expect("load the catalog");
    let listed: BTreeSet<String> = catalog.core.iter().map(|p| p.package.clone()).collect();
    let mut expected = members("core");
    assert!(expected.remove(FRAMEWORK), "core/spakky is a member");

    assert_eq!(listed, expected);
}

#[test]
fn names_expect_distribution_name_without_its_prefix() {
    let catalog = Catalog::load().expect("load the catalog");

    for package in catalog.plugins.iter().chain(&catalog.core) {
        assert_eq!(format!("spakky-{}", package.name), package.package);
        assert!(
            !package.description.is_empty(),
            "{} has no description",
            package.name
        );
    }
}

#[test]
fn core_of_plugins_expect_listed_core_packages() {
    let catalog = Catalog::load().expect("load the catalog");
    let core: BTreeSet<&str> = catalog.core.iter().map(|p| p.package.as_str()).collect();

    for plugin in &catalog.plugins {
        for needed in &plugin.core {
            assert!(
                core.contains(needed.as_str()),
                "{}: unknown core package {needed}",
                plugin.name
            );
        }
    }
}

/// The variables of a package are the fields of its settings classes, no
/// more and no fewer: a field that is added, renamed or removed in the source,
/// or that loses its default, fails here until `catalog.toml` follows.
#[test]
fn environment_variables_expect_exactly_the_settings_fields_with_the_same_required_ones() {
    let catalog = Catalog::load().expect("load the catalog");
    let check = |directory: &str, package: &Package| {
        let source = settings_variables(
            &repository()
                .join(directory)
                .join(&package.package)
                .join("src"),
        );
        let listed: BTreeMap<String, bool> = package
            .env
            .iter()
            .map(|variable| (variable.name.clone(), variable.required))
            .chain(package.env_omitted.iter().map(|name| (name.clone(), false)))
            .collect();
        assert_eq!(
            listed.len(),
            package.env.len() + package.env_omitted.len(),
            "{}: a variable is listed twice",
            package.package
        );
        let names = |variables: &BTreeMap<String, bool>| -> BTreeSet<String> {
            variables.keys().cloned().collect()
        };
        assert_eq!(
            names(&listed),
            names(&source),
            "{}: `env` and `env_omitted` (left) are not the fields of its settings classes (right)",
            package.package
        );
        let required = |variables: &BTreeMap<String, bool>| -> BTreeSet<String> {
            variables
                .iter()
                .filter(|(_, required)| **required)
                .map(|(name, _)| name.clone())
                .collect()
        };
        assert_eq!(
            required(&listed),
            required(&source),
            "{}: `required` (left) is not the fields without a default (right)",
            package.package
        );
        if let Some(prefix) = &package.env_prefix {
            for name in listed.keys() {
                assert!(
                    name.starts_with(prefix),
                    "{name} does not start with {prefix}"
                );
            }
        }
        assert_eq!(
            package.env_prefix.is_some(),
            !listed.is_empty(),
            "{}: env_prefix is given exactly when there are variables",
            package.package
        );
    };
    for plugin in &catalog.plugins {
        check("plugins", plugin);
    }
    for core in &catalog.core {
        check("core", core);
    }
}

#[test]
fn settings_fields_expect_required_only_without_a_default() {
    let scratch = std::env::temp_dir().join(format!("spakky-cli-settings-{}", std::process::id()));
    fs::create_dir_all(&scratch).expect("create the scratch directory");
    fs::write(scratch.join("constants.py"), "PREFIX = \"APP__\"\n").expect("write constants");
    fs::write(
        scratch.join("config.py"),
        "class Plain:\n    ignored: int\n\n\
         class AppConfig(BaseSettings):\n\
         \x20   model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(env_prefix=PREFIX)\n\
         \x20   LIMIT: ClassVar[int] = 5\n\
         \x20   url: str\n\
         \x20   size: int = LIMIT\n\
         \x20   token: str = Field(min_length=1)\n\
         \x20   name: str = Field(default=\"app\")\n\
         \x20   tags: list[str] = Field(default_factory=list)\n",
    )
    .expect("write the settings class");

    let variables = settings_variables(&scratch);
    fs::remove_dir_all(&scratch).expect("remove the scratch directory");

    let expected: BTreeMap<String, bool> = [
        ("APP__URL", true),
        ("APP__SIZE", false),
        ("APP__TOKEN", true),
        ("APP__NAME", false),
        ("APP__TAGS", false),
    ]
    .into_iter()
    .map(|(name, required)| (name.to_owned(), required))
    .collect();
    assert_eq!(variables, expected);
}

#[test]
fn templates_expect_known_plugins_and_files_for_every_template_and_kind() {
    let catalog = Catalog::load().expect("load the catalog");
    let templates = Templates::load().expect("load the templates");

    for template in &catalog.templates {
        for plugin in &template.plugins {
            assert!(
                catalog.package(plugin).is_some(),
                "{}: unknown plugin {plugin}",
                template.name
            );
        }
        let files = templates.under(&format!("init/{}", template.name));
        assert!(
            files.iter().any(|file| file.ends_with("/main.py.jinja")),
            "{} has no main.py",
            template.name
        );
    }
    for kind in &catalog.generate {
        let files = templates.under(&format!("generate/{}", kind.name));
        assert!(!files.is_empty(), "{} has no template", kind.name);
        for needed in &kind.requires {
            assert!(
                needed == "pydantic-settings" || catalog.package(needed).is_some(),
                "{}: unknown requirement {needed}",
                kind.name
            );
        }
    }
}

#[test]
fn run_kinds_expect_every_kind_a_template_starts_as_with_a_command_for_its_target() {
    let catalog = Catalog::load().expect("the catalog");

    for template in &catalog.templates {
        let run = template.run.for_package("shop");
        let kind = catalog
            .run_kind(&run.kind)
            .unwrap_or_else(|failure| panic!("{}: {failure}", template.name));
        assert!(
            kind.command_for(&run.target).contains(&run.target),
            "{}: the command of '{}' does not name the target",
            template.name,
            kind.kind
        );
    }
    let kinds: Vec<&str> = catalog.run.iter().map(|run| run.kind.as_str()).collect();
    assert_eq!(kinds, ["asgi", "celery", "module"]);
}

/// What starts without a server must not be skipped by the start check, and
/// what is added with a package must not be a package of the catalog itself.
#[test]
fn services_and_dependencies_expect_names_and_no_framework_package() {
    let catalog = Catalog::load().expect("the catalog");
    let mut services = BTreeSet::new();

    for package in catalog.plugins.iter().chain(&catalog.core) {
        if let Some(service) = &package.needs_service {
            assert!(!service.is_empty(), "{}", package.name);
            services.insert((package.name.as_str(), service.as_str()));
        }
        for dependency in &package.dependencies {
            assert!(
                catalog.package(dependency).is_none() && dependency != FRAMEWORK,
                "{}: {dependency} belongs in `core`",
                package.name
            );
        }
    }
    assert_eq!(
        services,
        BTreeSet::from([
            ("kafka", "kafka"),
            ("rabbitmq", "rabbitmq"),
            ("redis", "redis")
        ])
    );
}

#[test]
fn kinds_and_templates_expect_a_layer_and_an_icon_for_an_editor() {
    const LAYERS: [&str; 5] = [
        "domain",
        "application",
        "interfaces",
        "infrastructure",
        "plugin",
    ];
    let catalog = Catalog::load().expect("load the catalog");

    for kind in &catalog.generate {
        assert!(LAYERS.contains(&kind.category.as_str()), "{}", kind.name);
        assert!(!kind.icon.is_empty(), "{}", kind.name);
        assert_eq!(kind.category == "plugin", kind.name == "plugin");
    }
    for template in &catalog.templates {
        assert!(!template.icon.is_empty(), "{}", template.name);
    }
}

#[test]
fn templates_and_run_kinds_expect_the_words_an_editor_shows() {
    let catalog = Catalog::load().expect("load the catalog");

    for template in &catalog.templates {
        assert!(!template.title.is_empty(), "{}", template.name);
        assert!(template.example.ends_with('.'), "{}", template.name);
    }
    let summaries: Vec<&str> = catalog
        .run
        .iter()
        .map(|kind| kind.summary.as_str())
        .collect();
    assert_eq!(
        summaries,
        [
            "Served by uvicorn",
            "Runs as a Celery worker",
            "Runs with python -m"
        ]
    );
}
