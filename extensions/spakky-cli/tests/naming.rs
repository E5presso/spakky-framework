//! Names that are Python keywords: a command either refuses them or writes files that parse.

mod support;

use std::fs;
use std::path::Path;

use spakky_cli::catalog::Catalog;
use spakky_cli::naming::Name;
use support::Scratch;

const KEYWORD_NAMES: [&str; 8] = [
    "None", "none", "True", "False", "import", "class", "Async", "is",
];

/// A project called `shop` with every distribution the generate kinds need.
fn shop(scratch: &Scratch) {
    let mut arguments = vec!["init", "shop", "--template", "web", "--no-sync"];
    for plugin in ["sqlalchemy", "mediator", "celery", "grpc", "typer"] {
        arguments.extend(["--plugin", plugin]);
    }
    let output = scratch.spakky(&arguments);
    assert!(output.status.success(), "init shop");
    let manifest = scratch.read("shop/pyproject.toml");
    scratch.write(
        "shop/pyproject.toml",
        &manifest.replace(
            "    \"spakky\",\n",
            "    \"spakky\",\n    \"pydantic-settings\",\n",
        ),
    );
}

/// Every `*.py` below `directory` that is not valid Python.
fn broken_sources(directory: &Path, broken: &mut Vec<String>) {
    for entry in fs::read_dir(directory).into_iter().flatten().flatten() {
        let path = entry.path();
        if path.is_dir() {
            broken_sources(&path, broken);
        } else if path.extension().is_some_and(|extension| extension == "py") {
            let text = fs::read_to_string(&path).expect("read a source file");
            if let Err(error) = ruff_python_parser::parse_module(&text) {
                broken.push(format!("{}: {error}", path.display()));
            }
        }
    }
}

#[test]
fn parse_names_whose_class_or_module_is_a_keyword_expect_usage_failure() {
    for text in ["None", "none", "True", "true", "FALSE", "import", "class"] {
        let failure = Name::parse(text).expect_err("a keyword");

        assert_eq!(failure.exit_code(), 2, "{text}");
    }
    assert_eq!(Name::parse("Nones").expect("no keyword").pascal, "Nones");
    assert_eq!(Name::spelled("None").expect("spelled").pascal, "None");
}

#[test]
fn generate_keyword_without_a_suffix_expect_usage_failure_and_nothing_written() {
    let scratch = Scratch::new("naming");
    shop(&scratch);

    for name in ["None", "True", "False", "none", "import"] {
        let output = scratch.spakky(&["generate", "pod", name, "--project", "shop", "--no-format"]);

        assert_eq!(output.status.code(), Some(2), "pod {name}");
        assert!(
            String::from_utf8_lossy(&output.stderr).contains("Python keyword"),
            "pod {name}"
        );
    }
    assert!(!scratch.path("shop/src/shop/application/services").exists());
}

#[test]
fn generate_keyword_with_a_suffix_expect_class_named_with_the_suffix() {
    let scratch = Scratch::new("naming");
    shop(&scratch);

    let output = scratch.spakky(&[
        "generate",
        "usecase",
        "None",
        "--project",
        "shop",
        "--no-format",
    ]);

    assert!(output.status.success());
    let source = scratch.read("shop/src/shop/application/usecases/none_use_case.py");
    assert!(source.contains("class NoneUseCase"));
}

#[test]
fn generate_aspect_named_by_a_keyword_expect_usage_failure() {
    let scratch = Scratch::new("naming");
    shop(&scratch);

    // The aspect template also writes the annotation class `None`.
    let output = scratch.spakky(&[
        "generate",
        "aspect",
        "None",
        "--project",
        "shop",
        "--no-format",
    ]);

    assert_eq!(output.status.code(), Some(2));
    assert!(!scratch.path("shop/src/shop/aspects").exists());
}

#[test]
fn generate_every_kind_with_keyword_names_expect_refusal_or_files_that_parse() {
    let catalog = Catalog::load().expect("the catalog");

    for kind in &catalog.generate {
        let scratch = Scratch::new("naming");
        shop(&scratch);
        for name in KEYWORD_NAMES {
            let output = scratch.spakky(&[
                "generate",
                &kind.name,
                name,
                "--project",
                "shop",
                "--no-format",
            ]);
            let code = output.status.code();
            assert!(
                matches!(code, Some(0..=2)),
                "{} {name}: exit code {code:?}",
                kind.name
            );
        }
        let mut broken = Vec::new();
        broken_sources(&scratch.path("shop"), &mut broken);
        assert!(broken.is_empty(), "{}: {broken:#?}", kind.name);
    }
}

#[test]
fn init_with_keyword_names_expect_refusal_or_files_that_parse() {
    for name in KEYWORD_NAMES {
        let scratch = Scratch::new("naming");
        let output = scratch.spakky(&["init", name, "--template", "cli", "--no-sync"]);
        let code = output.status.code();

        assert!(matches!(code, Some(0 | 2)), "{name}: exit code {code:?}");
        let mut broken = Vec::new();
        broken_sources(&scratch.root, &mut broken);
        assert!(broken.is_empty(), "{name}: {broken:#?}");
    }
    let scratch = Scratch::new("naming");
    let refused = scratch.spakky(&["init", "import", "--template", "cli", "--no-sync"]);
    assert_eq!(refused.status.code(), Some(2));
    let renamed = scratch.spakky(&[
        "init",
        "import",
        "--template",
        "cli",
        "--no-sync",
        "--package",
        "imports",
    ]);
    assert!(renamed.status.success());
}
