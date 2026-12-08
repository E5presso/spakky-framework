//! Edits of `pyproject.toml`: everything the command was not asked to change stays.

mod support;

use spakky_cli::manifest::Manifest;
use support::Scratch;

/// `pyproject.toml` with `dependencies`, after `remove` of each of `distributions`.
fn removed(dependencies: &str, distributions: &[&str]) -> String {
    let scratch = Scratch::new("edits");
    scratch.write(
        "pyproject.toml",
        &format!("[project]\nname = \"app\"\n{dependencies}\n[tool.other]\nkey = 1\n"),
    );
    let mut manifest = Manifest::read(&scratch.root).expect("read the manifest");
    for distribution in distributions {
        assert!(manifest.remove(distribution).expect("remove"));
    }
    manifest.save().expect("save the manifest");
    let text = scratch.read("pyproject.toml");
    text.parse::<toml::Table>().expect("valid TOML");
    text.strip_prefix("[project]\nname = \"app\"\n")
        .and_then(|text| text.strip_suffix("\n[tool.other]\nkey = 1\n"))
        .expect("the rest of the file is untouched")
        .to_owned()
}

const COMMENTED: &str = "dependencies = [
    \"spakky>=16\",  # keep me: framework
    # web stuff
    \"spakky-fastapi[standard]>=16.0.0 ; python_version >= '3.12'\",  # fastapi note
    # my note about requests
    \"requests\",
]";

#[test]
fn remove_middle_dependency_expect_its_comments_gone_and_the_others_kept() {
    assert_eq!(
        removed(COMMENTED, &["spakky-fastapi"]),
        "dependencies = [
    \"spakky>=16\",  # keep me: framework
    # my note about requests
    \"requests\",
]"
    );
}

#[test]
fn remove_first_dependency_expect_comment_after_the_bracket_and_next_lines_kept() {
    assert_eq!(
        removed(COMMENTED, &["spakky"]),
        "dependencies = [
    # web stuff
    \"spakky-fastapi[standard]>=16.0.0 ; python_version >= '3.12'\",  # fastapi note
    # my note about requests
    \"requests\",
]"
    );
    assert_eq!(
        removed(
            "dependencies = [  # runtime\n    # the framework\n    \"spakky\",  # core\n    \"requests\",\n]",
            &["spakky"]
        ),
        "dependencies = [  # runtime\n    \"requests\",\n]"
    );
}

#[test]
fn remove_last_dependency_expect_comment_of_the_line_before_kept() {
    assert_eq!(
        removed(COMMENTED, &["requests"]),
        "dependencies = [
    \"spakky>=16\",  # keep me: framework
    # web stuff
    \"spakky-fastapi[standard]>=16.0.0 ; python_version >= '3.12'\",  # fastapi note
]"
    );
    // Without a comma after the last element, its comment is written after it.
    assert_eq!(
        removed(
            "dependencies = [\n    \"spakky\",  # core\n    \"requests\"  # http\n]",
            &["requests"]
        ),
        "dependencies = [\n    \"spakky\"  # core\n]"
    );
}

#[test]
fn remove_dependency_below_a_blank_line_expect_comments_above_the_blank_line_kept() {
    assert_eq!(
        removed(
            "dependencies = [\n    \"spakky\",\n    # --- web ---\n\n    # served by uvicorn\n    \"spakky-fastapi\",\n    \"requests\",\n]",
            &["spakky-fastapi"]
        ),
        "dependencies = [\n    \"spakky\",\n    # --- web ---\n\n    \"requests\",\n]"
    );
}

#[test]
fn remove_dependency_below_a_comment_and_a_blank_line_expect_the_detached_comment_kept() {
    assert_eq!(
        removed(
            "dependencies = [\n    \"spakky\",\n\n    # detached comment\n\n    \"spakky-fastapi\",\n    \"httpx\",\n]",
            &["spakky-fastapi"]
        ),
        "dependencies = [\n    \"spakky\",\n\n    # detached comment\n\n    \"httpx\",\n]"
    );
}

#[test]
fn remove_from_one_line_array_expect_one_line_array() {
    let inline = "dependencies = [\"spakky\", \"spakky-fastapi\", \"requests\"]";

    assert_eq!(
        removed(inline, &["spakky"]),
        "dependencies = [\"spakky-fastapi\", \"requests\"]"
    );
    assert_eq!(
        removed(inline, &["spakky-fastapi"]),
        "dependencies = [\"spakky\", \"requests\"]"
    );
    assert_eq!(
        removed(inline, &["requests"]),
        "dependencies = [\"spakky\", \"spakky-fastapi\"]"
    );
    assert_eq!(
        removed("dependencies = [\"spakky\"]", &["spakky"]),
        "dependencies = []"
    );
}

#[test]
fn remove_every_dependency_expect_empty_array_that_parses() {
    assert_eq!(
        removed(
            "dependencies = [\n    \"spakky\",  # core\n    \"requests\",\n]",
            &["spakky", "requests"]
        ),
        "dependencies = [\n]"
    );
}
