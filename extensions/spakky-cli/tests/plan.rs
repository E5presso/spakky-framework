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
fn rollback_of_a_root_below_new_directories_expect_only_the_created_ones_removed() {
    let scratch = Scratch::new("plan-parents");
    scratch.write("mine/kept.txt", "mine\n");
    let mut inside_new = Plan::new(&scratch.path("d1/d2/project"));
    inside_new.add("pyproject.toml", String::new());
    let mut inside_mine = Plan::new(&scratch.path("mine/d2/project"));
    inside_mine.add("pyproject.toml", String::new());

    inside_new.write().expect("write the plan").rollback();
    inside_mine.write().expect("write the plan").rollback();

    assert!(!scratch.path("d1").exists());
    assert!(!scratch.path("mine/d2").exists());
    assert_eq!(scratch.read("mine/kept.txt"), "mine\n");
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

const WIDTH: usize = 88;

#[test]
fn fold_import_that_fits_expect_one_line_without_parentheses() {
    let written = "import pytest\n\nfrom shop.bootstrap import (\n    create_application,\n)\nfrom shop.models import (\n    Order,\n    OrderLine,\n)\n\nX = 1\n";

    let folded = spakky_cli::layout::fold(written, WIDTH);

    assert_eq!(
        folded,
        "import pytest\n\nfrom shop.bootstrap import create_application\nfrom shop.models import Order, OrderLine\n\nX = 1\n"
    );
}

#[test]
fn fold_import_at_and_over_the_width_expect_only_the_fitting_one_joined() {
    // `from <module> import Order` is 88 columns with the first module and 89 with the second.
    let fits = format!("shop.{}", "a".repeat(88 - "from shop. import Order".len()));
    let too_long = format!("{fits}a");
    let written = |module: &str| format!("from {module} import (\n    Order,\n)\n");

    let joined = spakky_cli::layout::fold(&written(&fits), WIDTH);
    let kept = spakky_cli::layout::fold(&written(&too_long), WIDTH);

    assert_eq!(joined, format!("from {fits} import Order\n"));
    assert_eq!(joined.trim_end().chars().count(), WIDTH);
    assert_eq!(kept, written(&too_long));
}

#[test]
fn fold_signature_and_class_header_expect_joined_with_parentheses_when_they_fit() {
    let written = "class OrderUseCase(\n    IAsyncCommandUseCase[OrderCommand, str],\n):\n    @override\n    async def run(\n        self,\n        command: OrderCommand,\n    ) -> str:\n        return command.subject\n";
    let long = "a".repeat(60);
    let too_long =
        format!("    def run(\n        self,\n        command: {long},\n    ) -> {long}:\n");

    assert_eq!(
        spakky_cli::layout::fold(written, WIDTH),
        "class OrderUseCase(IAsyncCommandUseCase[OrderCommand, str]):\n    @override\n    async def run(self, command: OrderCommand) -> str:\n        return command.subject\n"
    );
    assert_eq!(spakky_cli::layout::fold(&too_long, WIDTH), too_long);
}

#[test]
fn fold_other_statements_and_nested_items_expect_text_unchanged() {
    let call = "result = runner.invoke(\n    application,\n    arguments,\n)\n";
    let nested = "def build(\n    first: dict[\n        str,\n        int,\n    ],\n) -> None:\n    return None\n";
    let unfinished = "from shop.models import (\n    Order,\n";

    for written in [call, nested, unfinished] {
        assert_eq!(spakky_cli::layout::fold(written, WIDTH), written);
    }
}
