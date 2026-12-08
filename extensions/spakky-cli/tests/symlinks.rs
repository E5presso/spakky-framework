//! Symbolic links where a command wants to write: nothing is written through them.
#![cfg(unix)]

mod support;

use std::os::unix::fs::symlink;

use spakky_cli::plan::Plan;
use support::Scratch;

/// A link at `link` inside the scratch directory to `outside/<name>`, which does not exist.
fn dangle(scratch: &Scratch, link: &str, name: &str) {
    std::fs::create_dir_all(scratch.path("outside")).expect("create the outside directory");
    let path = scratch.path(link);
    std::fs::create_dir_all(path.parent().expect("a parent")).expect("create the parent");
    symlink(scratch.path("outside").join(name), path).expect("create the link");
}

fn outside(scratch: &Scratch) -> Vec<String> {
    let mut names: Vec<String> = std::fs::read_dir(scratch.path("outside"))
        .expect("read the outside directory")
        .flatten()
        .map(|entry| entry.file_name().to_string_lossy().into_owned())
        .collect();
    names.sort();
    names
}

#[test]
fn plan_with_dangling_link_at_a_planned_path_expect_conflict_and_nothing_written() {
    let scratch = Scratch::new("symlinks");
    dangle(&scratch, "project/README.md", "README.md");
    let mut plan = Plan::new(&scratch.path("project"));
    plan.add("pyproject.toml", "[project]\n".to_owned());
    plan.add("README.md", "# project\n".to_owned());
    plan.add_if_missing("README.md", "# again\n".to_owned());

    let failure = plan.write().expect_err("the link is in the way");

    assert_eq!(plan.conflicts(), ["README.md"]);
    assert!(failure.to_string().contains("README.md"));
    assert!(outside(&scratch).is_empty());
    assert!(!scratch.path("project/pyproject.toml").exists());
}

#[test]
fn init_with_force_into_directory_with_dangling_link_expect_failure_and_nothing_outside() {
    let scratch = Scratch::new("symlinks");
    dangle(&scratch, "shop/README.md", "README.md");

    let output = scratch.spakky(&["init", "shop", "--template", "web", "--no-sync", "--force"]);

    assert_eq!(output.status.code(), Some(1));
    assert!(String::from_utf8_lossy(&output.stderr).contains("README.md"));
    assert!(outside(&scratch).is_empty());
    assert!(!scratch.path("shop/pyproject.toml").exists());
}

#[test]
fn generate_onto_dangling_link_expect_failure_and_nothing_outside() {
    let scratch = Scratch::new("symlinks");
    let created = scratch.spakky(&["init", "shop", "--template", "minimal", "--no-sync"]);
    assert!(created.status.success());
    dangle(
        &scratch,
        "shop/src/shop/application/services/clock.py",
        "clock.py",
    );
    dangle(
        &scratch,
        "shop/src/shop/application/services/__init__.py",
        "__init__.py",
    );

    let output = scratch.spakky(&["generate", "pod", "Clock", "--project", "shop"]);

    assert_eq!(output.status.code(), Some(1));
    assert!(outside(&scratch).is_empty());
    assert!(
        !scratch
            .path("shop/tests/application/services/test_clock.py")
            .exists()
    );
}

#[test]
fn add_with_dangling_env_example_expect_failure_manifest_restored_and_nothing_outside() {
    let scratch = Scratch::new("symlinks");
    let created = scratch.spakky(&["init", "shop", "--template", "minimal", "--no-sync"]);
    assert!(created.status.success());
    std::fs::remove_file(scratch.path("shop/.env.example")).expect("remove the example");
    dangle(&scratch, "shop/.env.example", "env");
    let manifest = scratch.read("shop/pyproject.toml");

    let output = scratch.spakky(&["add", "fastapi", "--project", "shop", "--no-sync"]);

    assert_eq!(output.status.code(), Some(1));
    assert!(String::from_utf8_lossy(&output.stderr).contains("symbolic link"));
    assert!(outside(&scratch).is_empty());
    assert_eq!(scratch.read("shop/pyproject.toml"), manifest);
}

#[test]
fn image_with_dangling_dockerfile_or_dockerignore_expect_nothing_outside() {
    let scratch = Scratch::new("symlinks");
    let created = scratch.spakky(&["init", "shop", "--template", "web", "--no-sync"]);
    assert!(created.status.success());
    dangle(&scratch, "shop/.dockerignore", "dockerignore");

    let ignored = scratch.spakky(&["image", "--project", "shop", "--no-build", "--json"]);

    assert!(ignored.status.success());
    assert!(scratch.path("shop/Dockerfile").is_file());
    assert!(outside(&scratch).is_empty());

    std::fs::remove_file(scratch.path("shop/Dockerfile")).expect("remove the Dockerfile");
    dangle(&scratch, "shop/Dockerfile", "Dockerfile");
    let refused = scratch.spakky(&["image", "--project", "shop", "--no-build"]);

    assert_eq!(refused.status.code(), Some(1));
    assert!(String::from_utf8_lossy(&refused.stderr).contains("symbolic link"));
    assert!(outside(&scratch).is_empty());
}

#[test]
fn init_onto_dangling_link_for_the_project_directory_expect_failure_and_the_link_kept() {
    let scratch = Scratch::new("symlinks");
    dangle(&scratch, "dang", "target");

    let output = scratch.spakky(&["init", "dang", "--template", "minimal", "--no-sync"]);

    assert_eq!(output.status.code(), Some(1));
    assert!(String::from_utf8_lossy(&output.stderr).contains("symbolic link"));
    assert!(
        std::fs::symlink_metadata(scratch.path("dang")).is_ok(),
        "the link is not this command's to remove"
    );
    assert!(outside(&scratch).is_empty());
}

/// A dry run refuses what the real run refuses.
#[test]
fn init_with_dry_run_onto_dangling_project_directory_expect_failure_and_nothing_outside() {
    let scratch = Scratch::new("symlinks");
    dangle(&scratch, "shop", "shop");

    let output = scratch.spakky(&["init", "shop", "--template", "web", "--dry-run"]);

    assert_eq!(output.status.code(), Some(1));
    assert!(String::from_utf8_lossy(&output.stderr).contains("symbolic link"));
    assert!(outside(&scratch).is_empty());
}
