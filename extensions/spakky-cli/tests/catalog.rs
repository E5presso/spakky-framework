//! The built-in catalog against the workspace it describes.

use std::collections::BTreeSet;
use std::fs;
use std::path::{Path, PathBuf};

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

fn python_sources(directory: &Path, text: &mut String) {
    for entry in fs::read_dir(directory).into_iter().flatten().flatten() {
        let path = entry.path();
        if path.is_dir() {
            python_sources(&path, text);
        } else if path.extension().is_some_and(|extension| extension == "py") {
            text.push_str(&fs::read_to_string(&path).expect("read a source file"));
        }
    }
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

/// Every variable is `<prefix><FIELD>` of a settings class in the package's
/// source: the prefix is a string literal there and the field is declared.
#[test]
fn environment_variables_expect_prefix_and_field_in_the_package_source() {
    let catalog = Catalog::load().expect("load the catalog");
    let check = |directory: &str, package: &Package| {
        if package.env.is_empty() {
            return;
        }
        let mut source = String::new();
        python_sources(
            &repository()
                .join(directory)
                .join(&package.package)
                .join("src"),
            &mut source,
        );
        let prefix = package
            .env_prefix
            .as_deref()
            .expect("a package with variables has a prefix");
        assert!(
            source.contains(&format!("\"{prefix}\"")),
            "{}: no \"{prefix}\" in its source",
            package.package
        );
        for variable in &package.env {
            let rest = variable
                .name
                .strip_prefix(prefix)
                .unwrap_or_else(|| panic!("{} does not start with {prefix}", variable.name));
            // `SPAKKY_FASTAPI_ACTUATOR_ENABLED` belongs to a second class with a longer prefix.
            let found = (0..rest.len())
                .filter(|at| *at == 0 || rest.as_bytes()[*at - 1] == b'_')
                .any(|at| {
                    let field = rest[at..].to_ascii_lowercase();
                    let longer = format!("\"{prefix}{}\"", &rest[..at]);
                    (at == 0 || source.contains(&longer))
                        && source.contains(&format!("\n    {field}: "))
                });
            assert!(found, "{}: no field for {}", package.package, variable.name);
        }
    };
    for plugin in &catalog.plugins {
        check("plugins", plugin);
    }
    for core in &catalog.core {
        check("core", core);
    }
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
