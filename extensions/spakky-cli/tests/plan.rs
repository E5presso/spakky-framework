//! Planned files are written all or none, and names are read in any spelling.

mod support;

use spakky_cli::catalog::Catalog;
use spakky_cli::envfile::EnvFile;
use spakky_cli::naming::Name;
use spakky_cli::plan::Plan;
use support::Scratch;

#[test]
fn write_expect_files_and_missing_directories_created() {
    let scratch = Scratch::new("plan-write");
    let mut plan = Plan::new(&scratch.root);
    plan.add("src/app/__init__.py", String::new());
    plan.add("src/app/main.py", "print()\n".to_owned());
    plan.add("src/app/main.py", "ignored\n".to_owned());

    plan.write().expect("write the plan");

    assert_eq!(plan.paths(), ["src/app/__init__.py", "src/app/main.py"]);
    assert_eq!(scratch.read("src/app/main.py"), "print()\n");
}

#[test]
fn write_with_existing_file_expect_failure_and_nothing_written() {
    let scratch = Scratch::new("plan-conflict");
    scratch.write("b.txt", "mine\n");
    let mut plan = Plan::new(&scratch.root);
    plan.add("a.txt", "new\n".to_owned());
    plan.add("b.txt", "new\n".to_owned());
    plan.add_if_missing("b.txt", "other\n".to_owned());

    let failure = plan.write().expect_err("an existing file is in the way");

    assert_eq!(
        failure.message(),
        "refusing to overwrite existing files: b.txt"
    );
    assert!(!scratch.path("a.txt").exists());
    assert_eq!(scratch.read("b.txt"), "mine\n");
}

#[test]
fn write_that_fails_halfway_expect_created_files_and_directories_removed() {
    let scratch = Scratch::new("plan-rollback");
    scratch.write("blocker", "a file where a directory is planned\n");
    scratch.write("kept/mine.txt", "mine\n");
    let mut plan = Plan::new(&scratch.root);
    plan.add("new/deep/a.txt", "new\n".to_owned());
    plan.add("kept/b.txt", "new\n".to_owned());
    plan.add("blocker/c.txt", "new\n".to_owned());

    plan.write().expect_err("a file cannot hold a directory");

    assert!(!scratch.path("new").exists());
    assert!(!scratch.path("kept/b.txt").exists());
    assert_eq!(scratch.read("kept/mine.txt"), "mine\n");
}

#[test]
fn rollback_of_a_created_root_expect_root_removed_with_later_additions() {
    let scratch = Scratch::new("plan-root");
    let mut plan = Plan::new(&scratch.path("project"));
    plan.add("pyproject.toml", String::new());
    let written = plan.write().expect("write the plan");
    scratch.write("project/uv.lock", "added by a later step\n");

    written.rollback();

    assert!(!scratch.path("project").exists());
}

#[test]
fn parse_name_in_three_spellings_expect_same_name() {
    let expected = Name::parse("PlaceOrder").expect("a valid name");

    assert_eq!(expected.pascal, "PlaceOrder");
    assert_eq!(expected.snake, "place_order");
    assert_eq!(expected.kebab, "place-order");
    assert_eq!(Name::parse("place_order").expect("a valid name"), expected);
    assert_eq!(Name::parse("place-order").expect("a valid name"), expected);
}

#[test]
fn parse_invalid_names_expect_usage_failure() {
    for text in ["", "1st", "has space", "a/b", "class", "---"] {
        let failure = Name::parse(text).expect_err("an invalid name");

        assert_eq!(failure.exit_code(), 2, "{text}");
    }
}

#[test]
fn suffix_of_name_expect_added_once_and_removed() {
    let order = Name::parse("order").expect("a valid name");
    let controller = order.with_suffix("Controller").expect("a valid name");

    assert_eq!(controller.pascal, "OrderController");
    assert_eq!(controller.snake, "order_controller");
    assert_eq!(
        controller.with_suffix("Controller").expect("a valid name"),
        controller
    );
    assert_eq!(
        controller
            .without_suffix("Controller")
            .expect("a valid name"),
        order
    );
    assert_eq!(order.with_suffix("").expect("a valid name"), order);
}

#[test]
fn package_names_expect_lowercase_identifiers_only() {
    assert!(Name::is_package("shop_api2"));
    for text in ["", "Shop", "shop-api", "2shop", "import"] {
        assert!(!Name::is_package(text), "{text}");
    }
}

#[test]
fn environment_block_expect_added_once_and_removed_with_its_blank_line() {
    let catalog = Catalog::load().expect("load the catalog");
    let grpc = catalog.package("grpc").expect("the grpc plugin");
    let mediator = catalog.package("mediator").expect("the mediator plugin");
    let original = "APP=1\n";

    let added = EnvFile::with(original, grpc);

    assert_eq!(
        added,
        "APP=1\n\n# >>> spakky-grpc\n# SPAKKY_GRPC_BIND_ADDRESSES='[\"127.0.0.1:50051\"]'\n# SPAKKY_GRPC_HEALTH_SERVICE_ENABLED=true\n# SPAKKY_GRPC_REFLECTION_SERVICE_ENABLED=true\n# <<< spakky-grpc\n"
    );
    assert_eq!(EnvFile::with(&added, grpc), added);
    assert_eq!(EnvFile::with(original, mediator), original);
    assert_eq!(EnvFile::without(&added, "spakky-grpc"), original);
    assert_eq!(EnvFile::without(original, "spakky-grpc"), original);
    assert_eq!(
        EnvFile::without(&EnvFile::with("", grpc), "spakky-grpc"),
        ""
    );
}
