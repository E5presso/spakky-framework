//! The built-in catalog against the workspace it is built from.
//!
//! `plugins.json` is written by `scripts/build_plugin_catalog.py` from the
//! `spakky-plugin.toml` of every package. These tests fail when the committed
//! file is not what the packages say, when a package lacks its file, and when
//! the settings classes read here disagree with what the script read.

use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::{Path, PathBuf};

use spakky_cli::catalog::{Catalog, FRAMEWORK, Package, Publisher, Source};
use spakky_cli::installed::{ENTRY_POINT_GROUP, METADATA_FILE};
use spakky_cli::localized::Text;
use spakky_cli::settings::Settings;
use spakky_cli::templates::Templates;

const REGENERATE: &str = "run `uv run python scripts/build_plugin_catalog.py`";

fn repository() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("../..")
}

fn table(path: &Path) -> toml::Table {
    fs::read_to_string(path)
        .unwrap_or_else(|error| panic!("read {}: {error}", path.display()))
        .parse()
        .unwrap_or_else(|error| panic!("parse {}: {error}", path.display()))
}

/// The distribution names of the workspace members under `directory/` (`plugins`, `core`).
fn members(directory: &str) -> BTreeSet<String> {
    table(&repository().join("pyproject.toml"))["tool"]["uv"]["workspace"]["members"]
        .as_array()
        .expect("workspace members")
        .iter()
        .filter_map(|member| member.as_str())
        .filter_map(|member| member.strip_prefix(&format!("{directory}/")))
        .map(str::to_owned)
        .collect()
}

/// The directory of a package of the catalog in the repository.
fn directory(package: &Package) -> PathBuf {
    let parent = if package.is_core() { "core" } else { "plugins" };
    repository().join(parent).join(&package.package)
}

/// The `spakky-plugin.toml` of a package: next to the module its entry point names.
fn metadata_file(package: &Package) -> PathBuf {
    let manifest = table(&directory(package).join("pyproject.toml"));
    let entry_points = manifest["project"]
        .get("entry-points")
        .and_then(|groups| groups.get(ENTRY_POINT_GROUP))
        .and_then(toml::Value::as_table)
        .unwrap_or_else(|| panic!("{}: no {ENTRY_POINT_GROUP} entry point", package.package));
    let target = entry_points
        .values()
        .next()
        .and_then(toml::Value::as_str)
        .expect("an entry point target");
    let module = target.split(':').next().expect("a module");
    let mut path = directory(package).join("src");
    path.extend(
        module
            .rsplit_once('.')
            .expect("a module in a package")
            .0
            .split('.'),
    );
    path.join(METADATA_FILE)
}

fn strings(value: Option<&toml::Value>) -> Vec<String> {
    value
        .and_then(toml::Value::as_array)
        .map(|items| {
            items
                .iter()
                .map(|item| item.as_str().expect("a string").to_owned())
                .collect()
        })
        .unwrap_or_default()
}

fn both_languages(text: &Text, place: &str) {
    assert!(!text.en.trim().is_empty(), "{place}: no English text");
    assert!(
        text.ko.as_deref().is_some_and(|ko| !ko.trim().is_empty()),
        "{place}: no Korean text"
    );
}

#[test]
fn plugins_expect_every_workspace_plugin_and_no_other() {
    let catalog = Catalog::load().expect("load the catalog");
    let listed: BTreeSet<String> = catalog.plugins.iter().map(|p| p.package.clone()).collect();

    assert_eq!(listed, members("plugins"), "{REGENERATE}");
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

    assert_eq!(listed, expected, "{REGENERATE}");
}

#[test]
fn packages_expect_official_built_in_entries_named_without_the_prefix() {
    let catalog = Catalog::load().expect("load the catalog");

    for package in catalog.packages() {
        assert_eq!(format!("spakky-{}", package.name), package.package);
        assert_eq!(package.publisher, Publisher::Official, "{}", package.name);
        assert_eq!(package.source, Source::Builtin, "{}", package.name);
    }
}

/// The committed list says what each package's own file says: a file that
/// was edited without building the list again fails here.
#[test]
fn built_in_list_expect_what_the_metadata_file_of_each_package_says() {
    let catalog = Catalog::load().expect("load the catalog");

    for package in catalog.packages() {
        let file = metadata_file(package);
        assert!(
            file.is_file(),
            "{}: no {METADATA_FILE} at {}",
            package.package,
            file.display()
        );
        let described = table(&file);
        let name = &package.package;
        assert_eq!(described["schema"].as_integer(), Some(1), "{name}");
        assert_eq!(
            described["category"].as_str(),
            Some(package.category.as_str()),
            "{name}: {REGENERATE}"
        );
        let description = &described["description"];
        assert_eq!(
            (description["en"].as_str(), description["ko"].as_str()),
            (
                Some(package.description.en.as_str()),
                package.description.ko.as_deref()
            ),
            "{name}: {REGENERATE}"
        );
        assert_eq!(strings(described.get("core")), package.core, "{name}");
        assert_eq!(
            strings(described.get("dependencies")),
            package.dependencies,
            "{name}"
        );
        assert_eq!(
            described.get("needs_service").and_then(toml::Value::as_str),
            package.needs_service.as_deref(),
            "{name}"
        );
        let examples: Vec<(String, String, bool)> = described
            .get("env")
            .and_then(toml::Value::as_array)
            .map(|variables| {
                variables
                    .iter()
                    .map(|variable| {
                        (
                            variable["name"].as_str().expect("a name").to_owned(),
                            variable["example"].as_str().expect("an example").to_owned(),
                            variable.get("set").and_then(toml::Value::as_bool) == Some(true),
                        )
                    })
                    .collect()
            })
            .unwrap_or_default();
        let listed: Vec<(String, String, bool)> = package
            .env
            .iter()
            .map(|variable| {
                (
                    variable.name.clone(),
                    variable.example.clone(),
                    variable.set,
                )
            })
            .collect();
        assert_eq!(examples, listed, "{name}: {REGENERATE}");
        let note = |language: &str| {
            described
                .get("env_note")
                .map(|note| strings(note.get(language)))
        };
        assert_eq!(
            note("en"),
            package.env_note.as_ref().map(|note| note.en.clone()),
            "{name}: {REGENERATE}"
        );
        assert_eq!(
            note("ko"),
            package.env_note.as_ref().and_then(|note| note.ko.clone()),
            "{name}: {REGENERATE}"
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

/// The variables of a package are fields of its settings classes, with
/// `required` as the source says: a field that is renamed or removed, or that
/// loses its default, fails here until the list is built again. The list was
/// written by the Python script and the settings are read here in Rust, so
/// this also holds the two readers together.
#[test]
fn environment_variables_expect_settings_fields_with_the_same_required_ones() {
    let catalog = Catalog::load().expect("load the catalog");

    for package in catalog.packages() {
        let settings = Settings::read(&directory(package).join("src"));
        assert!(
            settings.unread.is_empty(),
            "{}: BaseSettings classes without a readable env_prefix: {:?}",
            package.package,
            settings.unread
        );
        let listed: BTreeMap<&str, bool> = package
            .env
            .iter()
            .map(|variable| (variable.name.as_str(), variable.required))
            .collect();
        assert_eq!(
            listed.len(),
            package.env.len(),
            "{}: a variable is listed twice",
            package.package
        );
        for (name, required) in &listed {
            assert_eq!(
                settings.variables.get(*name),
                Some(required),
                "{}: {name} is not a settings field, or `required` is out of date; {REGENERATE}",
                package.package
            );
        }
        for (name, required) in &settings.variables {
            assert!(
                !required || listed.contains_key(name.as_str()),
                "{}: {name} has no default, so {METADATA_FILE} needs an example for it",
                package.package
            );
        }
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
         class Loose(BaseSettings):\n    url: str\n\n\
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
    fs::write(scratch.join("broken.py"), "def (:").expect("write the broken file");

    let settings = Settings::read(&scratch);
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
    assert_eq!(settings.variables, expected);
    assert_eq!(settings.unread, ["Loose"]);
}

/// Every text a person reads is there in English and in Korean.
#[test]
fn texts_expect_english_and_korean_everywhere() {
    let catalog = Catalog::load().expect("load the catalog");

    for package in catalog.packages() {
        both_languages(&package.description, &package.package);
        if let Some(note) = &package.env_note {
            let korean = note.ko.as_ref().expect("Korean lines of the note");
            assert_eq!(note.en.len(), korean.len(), "{}", package.package);
        }
    }
    for template in &catalog.templates {
        both_languages(&template.description, &template.name);
        both_languages(&template.title, &template.name);
        both_languages(&template.example, &template.name);
    }
    for run in &catalog.run {
        both_languages(&run.description, &run.kind);
        both_languages(&run.summary, &run.kind);
    }
    for kind in &catalog.generate {
        both_languages(&kind.description, &kind.name);
    }
    for category in &catalog.categories {
        both_languages(&category.title, &category.name);
    }
}

#[test]
fn categories_expect_one_for_every_package_and_plugins_in_their_order() {
    let catalog = Catalog::load().expect("load the catalog");
    let names: Vec<&str> = catalog.categories.iter().map(|c| c.name.as_str()).collect();

    for package in catalog.packages() {
        assert!(
            names.contains(&package.category.as_str()),
            "{}: unknown category {}",
            package.package,
            package.category
        );
    }
    let mut seen: Vec<&str> = catalog
        .plugins
        .iter()
        .map(|p| p.category.as_str())
        .collect();
    seen.dedup();
    let expected: Vec<&str> = names
        .iter()
        .copied()
        .filter(|name| seen.contains(name))
        .collect();
    assert_eq!(seen, expected);
    assert!(catalog.categories.iter().all(|c| !c.icon.is_empty()));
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

    for package in catalog.packages() {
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

    let templates = Templates::load().expect("load the templates");
    let common = templates.under("init/common");
    for template in &catalog.templates {
        assert!(template.example.en.ends_with('.'), "{}", template.name);
        // A class an event reaches is one the example names, in every language.
        for class in &template.event_driven {
            let named = format!("@{class}");
            assert!(template.example.en.contains(&named), "{}", template.name);
            let korean = template.example.ko.as_deref().expect("Korean example");
            assert!(korean.contains(&named), "{}", template.name);
        }
        for omitted in &template.omit {
            assert!(
                common.contains(&format!("init/common/{omitted}")),
                "{}: {omitted} is not a common template",
                template.name
            );
        }
    }
    let event = catalog.template("event").expect("the event template");
    assert_eq!(event.event_driven, ["EventHandler"]);
    assert_eq!(event.plugins, ["mediator", "fastapi"]);
    let summaries: Vec<(&str, Option<&str>)> = catalog
        .run
        .iter()
        .map(|kind| (kind.summary.en.as_str(), kind.summary.ko.as_deref()))
        .collect();
    assert_eq!(
        summaries,
        [
            ("Served by uvicorn", Some("uvicorn으로 실행")),
            ("Runs as a Celery worker", Some("Celery worker로 실행")),
            ("Runs with python -m", Some("python -m으로 실행"))
        ]
    );
}
