//! Plugins found in the environment of a project by their entry point.
//!
//! The environment is written by the test: `*.dist-info` directories with
//! invented distributions. Python is never started.

mod support;

use spakky_cli::catalog::{Catalog, Publisher, Source};
use spakky_cli::installed::{entry_point_modules, plugins};
use spakky_cli::listing::{Listing, Reach};
use support::{Scratch, json, stderr, stdout};

const SITE: &str = ".venv/lib/python3.12/site-packages";

const DESCRIBED: &str = r#"schema = 1
category = "payments"
needs_service = "acme"
core = ["spakky-data"]
dependencies = ["acme-driver"]

[description]
en = "Acme payments"
ko = "Acme 결제"

[[env]]
name = "ACME_PAY__KEY"
example = "test-key"

[[env]]
name = "ACME_PAY__REGION"
example = "kr"
set = true
"#;

const SETTINGS: &str = "class AcmePayConfig(BaseSettings):\n\
    \x20   model_config = SettingsConfigDict(env_prefix=\"ACME_PAY__\")\n\
    \x20   key: str\n\
    \x20   region: str = \"kr\"\n";

/// Write the `*.dist-info` of a distribution into the environment of the project.
fn install(scratch: &Scratch, name: &str, version: &str, summary: &str, entry_points: &str) {
    let directory = format!("{SITE}/{}-{version}.dist-info", name.replace('-', "_"));
    scratch.write(
        &format!("{directory}/METADATA"),
        &format!(
            "Metadata-Version: 2.4\nName: {name}\nVersion: {version}\nSummary: {summary}\n\n# {name}\n\nSummary: not a header\n"
        ),
    );
    if !entry_points.is_empty() {
        scratch.write(&format!("{directory}/entry_points.txt"), entry_points);
    }
}

fn project() -> Scratch {
    let scratch = Scratch::new("installed");
    scratch.write(
        "pyproject.toml",
        "[project]\nname = \"shop\"\nversion = \"1.0.0\"\ndependencies = [\"spakky\", \"acme-pay>=2\", \"requests\"]\n",
    );
    // A plugin that describes itself, installed as files.
    install(
        &scratch,
        "Acme_Pay",
        "2.1.0",
        "Payments",
        "[console_scripts]\nacme = acme_pay.cli:main\n\n[spakky.plugins]\nacme-pay = acme_pay.main:initialize\n",
    );
    scratch.write(&format!("{SITE}/acme_pay/spakky-plugin.toml"), DESCRIBED);
    scratch.write(&format!("{SITE}/acme_pay/config.py"), SETTINGS);
    // A plugin without a metadata file.
    install(
        &scratch,
        "spakky-bare",
        "0.1.0",
        "A bare plugin",
        "[spakky.plugins]\nspakky-bare = spakky_bare.main:initialize\n",
    );
    // An editable install: a path file points at the sources.
    install(
        &scratch,
        "local-audit",
        "0.0.1",
        "Audit",
        "[spakky.plugins]\nlocal-audit = local_audit.main:initialize\n",
    );
    scratch.write(
        "elsewhere/src/local_audit/spakky-plugin.toml",
        "schema = 1\ncategory = \"observability\"\ndescription = \"Audit trail\"\n",
    );
    scratch.write(
        &format!("{SITE}/_local_audit.pth"),
        &format!(
            "import nothing\n{}\n",
            scratch.path("elsewhere/src").display()
        ),
    );
    // Not plugins: no entry point of the group.
    install(
        &scratch,
        "requests",
        "2.0.0",
        "HTTP",
        "[console_scripts]\nrequests = requests.cli:main\n",
    );
    install(&scratch, "plain", "1.0.0", "Nothing", "");
    scratch
}

#[test]
fn entry_point_modules_expect_only_modules_of_the_plugin_group() {
    let text = "[console_scripts]\ntool = tool.cli:main\n\n[spakky.plugins]\n# a comment\n\
                one = pkg.one.main:initialize\ntwo = pkg.two [extra]\nbad = ../etc/passwd:x\n\n[other]\nthree = pkg.three:x\n";

    assert_eq!(entry_point_modules(text), ["pkg.one.main", "pkg.two"]);
    assert!(entry_point_modules("[console_scripts]\ntool = tool:main\n").is_empty());
}

#[test]
fn plugins_expect_distributions_with_the_entry_point_described_by_their_own_file() {
    let scratch = project();

    let found = plugins(&scratch.root);

    let names: Vec<&str> = found.iter().map(|plugin| plugin.package.as_str()).collect();
    assert_eq!(names, ["acme-pay", "local-audit", "spakky-bare"]);
    let acme = &found[0];
    assert_eq!(acme.name, "acme-pay");
    assert_eq!(acme.source, Source::Installed);
    assert_eq!(acme.publisher, Publisher::Community);
    assert_eq!(acme.version.as_deref(), Some("2.1.0"));
    assert_eq!(acme.category, "payments");
    assert_eq!(acme.description.en, "Acme payments");
    assert_eq!(acme.description.ko.as_deref(), Some("Acme 결제"));
    assert_eq!(acme.needs_service.as_deref(), Some("acme"));
    assert_eq!(acme.dependencies, ["acme-driver"]);
    let variables: Vec<(&str, bool, bool)> = acme
        .env
        .iter()
        .map(|variable| (variable.name.as_str(), variable.required, variable.set))
        .collect();
    assert_eq!(
        variables,
        [
            ("ACME_PAY__KEY", true, false),
            ("ACME_PAY__REGION", false, true)
        ]
    );
    let audit = &found[1];
    assert_eq!(audit.category, "observability");
    assert_eq!(audit.description.en, "Audit trail");
    let bare = &found[2];
    assert_eq!(bare.name, "bare");
    assert_eq!(bare.category, "other");
    assert_eq!(bare.description.en, "A bare plugin");
}

#[test]
fn plugins_with_unusable_metadata_file_expect_described_by_the_summary() {
    let scratch = project();
    scratch.write(
        &format!("{SITE}/acme_pay/spakky-plugin.toml"),
        &DESCRIBED.replace("\"acme-driver\"", "\"acme @ https://example.test/a.whl\""),
    );

    let found = plugins(&scratch.root);

    assert_eq!(found[0].package, "acme-pay");
    assert_eq!(found[0].description.en, "Payments");
    assert!(found[0].dependencies.is_empty());
}

#[test]
fn plugins_of_project_without_environment_expect_none() {
    let scratch = Scratch::new("installed-none");
    scratch.write("pyproject.toml", "[project]\nname = \"shop\"\n");

    assert!(plugins(&scratch.root).is_empty());
}

#[test]
fn resolve_with_project_expect_installed_plugins_beside_the_list() {
    let scratch = project();

    let catalog = Catalog::resolve(&Listing::built_in(), Reach::Cached, Some(&scratch.root))
        .expect("the catalog");

    let acme = catalog.package("acme-pay").expect("the installed plugin");
    assert_eq!(acme.source, Source::Installed);
    assert_eq!(
        catalog.package("bare").expect("by short name").package,
        "spakky-bare"
    );
    assert_eq!(
        catalog.package("fastapi").expect("a listed plugin").source,
        Source::Builtin
    );
    let last: Vec<&str> = catalog
        .plugins
        .iter()
        .rev()
        .take(1)
        .map(|plugin| plugin.category.as_str())
        .collect();
    assert_eq!(last, ["payments"], "a category of its own comes last");
}

#[test]
fn catalog_and_info_commands_with_project_expect_the_installed_plugin() {
    let scratch = project();

    let listed = scratch.spakky(&["catalog", "--project", ".", "--json"]);
    let without = scratch.spakky(&["catalog", "--json"]);
    let information = scratch.spakky(&["info", "--json"]);
    let text = stdout(&scratch.spakky(&["info"]));

    assert!(listed.status.success(), "{}", stderr(&listed));
    let find = |output: &std::process::Output| {
        json(output)["plugins"]
            .as_array()
            .expect("plugins")
            .iter()
            .find(|plugin| plugin["package"] == "acme-pay")
            .cloned()
    };
    let acme = find(&listed).expect("the installed plugin");
    assert_eq!(acme["source"], "installed");
    assert_eq!(acme["publisher"], "community");
    assert_eq!(acme["description"]["ko"], "Acme 결제");
    assert!(find(&without).is_none());
    let packages = json(&information)["project"]["packages"].clone();
    let package = packages
        .as_array()
        .expect("packages")
        .iter()
        .find(|package| package["name"] == "acme-pay")
        .expect("the plugin among the packages of the project");
    assert_eq!(package["role"], "plugin");
    assert_eq!(package["publisher"], "community");
    assert_eq!(package["category"], "payments");
    assert_eq!(package["requirement"], ">=2");
    assert!(text.contains("plugin (payments, community)"), "{text}");
}

#[test]
fn add_and_remove_installed_plugin_expect_its_dependencies_and_variables() {
    let scratch = project();

    let added = scratch.spakky(&["add", "local-audit", "acme-pay", "--no-sync", "--json"]);
    let report = json(&added);
    let environment = scratch.read(".env.example");
    let removed = scratch.spakky(&["remove", "acme-pay", "--no-sync", "--json"]);

    assert!(added.status.success(), "{}", stderr(&added));
    assert_eq!(
        report["added"],
        serde_json::json!(["local-audit", "spakky-data", "acme-driver"])
    );
    assert_eq!(report["unchanged"], serde_json::json!(["acme-pay"]));
    assert_eq!(report["community"], serde_json::json!(["local-audit"]));
    assert!(
        environment.contains("ACME_PAY__KEY=test-key"),
        "{environment}"
    );
    assert!(environment.contains("ACME_PAY__REGION=kr"), "{environment}");
    assert!(removed.status.success(), "{}", stderr(&removed));
    assert_eq!(
        json(&removed)["removed"],
        serde_json::json!(["acme-pay", "acme-driver"])
    );
    assert!(!scratch.read(".env.example").contains("ACME_PAY__"));
}
