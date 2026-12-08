//! `spakky image` and `spakky init --docker`: the image files they write, and
//! what a fake container engine shows about the build.

mod support;

use serde_json::json;
use support::{Scratch, json as stdout_json, stderr, stdout, strings};

const FAILURE_EXIT_CODE: i32 = 1;
const USAGE_EXIT_CODE: i32 = 2;

fn project(scratch: &Scratch, kind: &str, target: &str) {
    scratch.write(
        "pyproject.toml",
        &format!(
            "[project]\nname = \"shop\"\nversion = \"1.2.3\"\nrequires-python = \">=3.13\"\n\n\
             [tool.spakky.run]\nkind = \"{kind}\"\ntarget = \"{target}\"\n"
        ),
    );
}

fn last_line(text: &str) -> &str {
    text.lines().last().unwrap_or_default()
}

#[test]
fn image_without_build_expect_dockerfile_and_dockerignore_written_and_nothing_started() {
    let scratch = Scratch::new("image-files");
    project(&scratch, "asgi", "shop.main:api");
    let missing = scratch.path("no-such-engine");

    let output = scratch.spakky_with(
        &["image", "--no-build", "--json"],
        &[("SPAKKY_DOCKER", &missing)],
    );

    assert!(output.status.success(), "{}", stderr(&output));
    assert_eq!(
        stdout_json(&output),
        json!({
            "project": "shop",
            "directory": scratch.root.display().to_string(),
            "tag": "shop:1.2.3",
            "engine": "docker",
            "dockerfile": "Dockerfile",
            "files": ["Dockerfile", ".dockerignore"],
            "built": false,
            "pushed": false,
        })
    );
    let dockerfile = scratch.read("Dockerfile");
    assert!(
        dockerfile.contains("FROM ghcr.io/astral-sh/uv:python3.13-trixie-slim AS builder\n"),
        "{dockerfile}"
    );
    assert!(dockerfile.contains("\nFROM python:3.13-slim-trixie\n"));
    assert!(dockerfile.contains("    uv sync --locked --no-install-project\n"));
    assert!(dockerfile.contains("ENV UV_NO_DEV=1\n"));
    assert!(dockerfile.contains("\nEXPOSE 8000\n"));
    assert_eq!(
        last_line(&dockerfile),
        r#"CMD ["uvicorn", "shop.main:api", "--host", "0.0.0.0", "--port", "8000"]"#
    );
    let ignored = scratch.read(".dockerignore");
    assert!(ignored.lines().any(|line| line == ".venv"));
    assert!(ignored.lines().any(|line| line == ".env"));
}

#[test]
fn dockerignore_expect_every_env_file_left_out_but_the_example() {
    let scratch = Scratch::new("image-env-files");
    project(&scratch, "asgi", "shop.main:api");

    scratch.spakky(&["image", "--no-build"]);

    let ignored = scratch.read(".dockerignore");
    let lines: Vec<&str> = ignored.lines().collect();
    let all = lines.iter().position(|line| *line == ".env.*");
    let example = lines.iter().position(|line| *line == "!.env.example");
    assert!(lines.contains(&".env"), "{ignored}");
    assert!(all.is_some(), "{ignored}");
    // A later pattern wins, so the exception has to come after what it excepts.
    assert!(example > all, "{ignored}");
}

#[test]
fn image_of_celery_and_module_projects_expect_their_commands_and_no_port() {
    for (kind, target, command) in [
        (
            "celery",
            "shop.main:celery",
            r#"CMD ["celery", "-A", "shop.main:celery", "worker"]"#,
        ),
        (
            "module",
            "shop.main",
            r#"CMD ["python", "-m", "shop.main"]"#,
        ),
    ] {
        let scratch = Scratch::new("image-kind");
        project(&scratch, kind, target);

        let output = scratch.spakky(&["image", "--no-build"]);

        let dockerfile = scratch.read("Dockerfile");
        assert!(output.status.success(), "{}", stderr(&output));
        assert_eq!(last_line(&dockerfile), command);
        assert!(!dockerfile.contains("EXPOSE"), "{kind}");
        assert!(dockerfile.ends_with("]\n"));
        assert!(stdout(&output).contains("Created\n  Dockerfile\n  .dockerignore\n"));
    }
}

#[test]
fn image_expect_python_of_python_version_file_before_requires_python() {
    let scratch = Scratch::new("image-python");
    project(&scratch, "module", "shop.main");
    scratch.write(".python-version", "3.14.1\n");

    scratch.spakky(&["image", "--no-build"]);

    assert!(
        scratch
            .read("Dockerfile")
            .contains("FROM python:3.14-slim-trixie\n")
    );
}

#[test]
fn image_with_an_existing_dockerfile_expect_it_kept_and_no_file_written() {
    let scratch = Scratch::new("image-own");
    project(&scratch, "asgi", "shop.main:api");
    scratch.write("Dockerfile", "FROM scratch\n");

    let output = scratch.spakky(&["image", "--no-build", "--json"]);

    assert_eq!(stdout_json(&output)["files"], json!([]));
    assert_eq!(scratch.read("Dockerfile"), "FROM scratch\n");
    assert!(!scratch.path(".dockerignore").exists());
}

#[test]
fn image_with_an_existing_dockerignore_expect_only_the_dockerfile_written() {
    let scratch = Scratch::new("image-ignore");
    project(&scratch, "asgi", "shop.main:api");
    scratch.write(".dockerignore", "secrets/\n");

    let output = scratch.spakky(&["image", "--no-build", "--json"]);

    assert_eq!(strings(&stdout_json(&output)["files"]), ["Dockerfile"]);
    assert_eq!(scratch.read(".dockerignore"), "secrets/\n");
}

#[test]
fn image_without_run_table_or_name_expect_failures_that_say_what_is_missing() {
    let unconfigured = Scratch::new("image-unconfigured");
    unconfigured.write("pyproject.toml", "[project]\nname = \"shop\"\n");
    let unnamed = Scratch::new("image-unnamed");
    unnamed.write(
        "pyproject.toml",
        "[tool.spakky.run]\nkind = \"module\"\ntarget = \"shop.main\"\n",
    );

    let no_run = unconfigured.spakky(&["image", "--no-build"]);
    let no_name = unnamed.spakky(&["image", "--no-build"]);
    let named = unnamed.spakky(&[
        "image",
        "--no-build",
        "--tag",
        "registry.test/shop:dev",
        "--json",
    ]);

    assert_eq!(no_run.status.code(), Some(FAILURE_EXIT_CODE));
    assert!(stderr(&no_run).contains("does not say how the application starts"));
    assert!(!unconfigured.path("Dockerfile").exists());
    assert_eq!(no_name.status.code(), Some(USAGE_EXIT_CODE));
    assert!(stderr(&no_name).contains("pass --tag"));
    assert_eq!(stdout_json(&named)["tag"], "registry.test/shop:dev");
}

#[test]
fn image_with_options_that_contradict_expect_exit_code_2() {
    let scratch = Scratch::new("image-usage");
    project(&scratch, "asgi", "shop.main:api");

    for arguments in [
        &["image", "--no-build", "--push"][..],
        &["image", "--engine", "containerd"],
    ] {
        let output = scratch.spakky(arguments);

        assert_eq!(output.status.code(), Some(USAGE_EXIT_CODE), "{arguments:?}");
    }
}

#[test]
fn init_with_docker_expect_the_files_image_would_write() {
    let scratch = Scratch::new("image-init");

    let created = scratch.spakky(&[
        "init",
        "shop",
        "--template",
        "worker",
        "--python",
        "3.13",
        "--no-sync",
        "--docker",
        "--json",
    ]);
    let files = stdout_json(&created);
    let from_init = scratch.read("shop/Dockerfile");
    let ignored_from_init = scratch.read("shop/.dockerignore");
    std::fs::remove_file(scratch.path("shop/Dockerfile")).expect("remove the Dockerfile");
    std::fs::remove_file(scratch.path("shop/.dockerignore")).expect("remove .dockerignore");
    let rebuilt = scratch.spakky(&["image", "--project", "shop", "--no-build"]);

    assert!(created.status.success(), "{}", stderr(&created));
    assert!(strings(&files["files"]).contains(&"Dockerfile"));
    assert!(strings(&files["files"]).contains(&".dockerignore"));
    assert!(rebuilt.status.success(), "{}", stderr(&rebuilt));
    assert_eq!(
        last_line(&from_init),
        r#"CMD ["celery", "-A", "shop.main:celery", "worker"]"#
    );
    assert_eq!(scratch.read("shop/Dockerfile"), from_init);
    assert_eq!(scratch.read("shop/.dockerignore"), ignored_from_init);
    assert!(
        scratch
            .read("shop/README.md")
            .contains("builds the Dockerfile")
    );
}

#[test]
fn init_without_docker_expect_no_image_files() {
    let scratch = Scratch::new("image-init-plain");

    let created = scratch.spakky(&["init", "shop", "--template", "web", "--no-sync"]);

    assert!(created.status.success(), "{}", stderr(&created));
    assert!(!scratch.path("shop/Dockerfile").exists());
    assert!(!scratch.path("shop/.dockerignore").exists());
}

#[cfg(unix)]
mod with_a_fake_engine {
    use super::*;

    #[test]
    fn image_expect_engine_builds_the_project_directory_with_the_tag() {
        let scratch = Scratch::new("image-build");
        scratch.write(
            "shop/pyproject.toml",
            "[project]\nname = \"shop\"\nversion = \"1.2.3\"\n\n\
             [tool.spakky.run]\nkind = \"asgi\"\ntarget = \"shop.main:api\"\n",
        );
        scratch.write("shop/uv.lock", "version = 1\n");
        let engine = scratch.script(
            "docker",
            &format!(
                "echo \"$PWD|$@\" >> '{}'\necho building\n",
                scratch.path("docker.log").display()
            ),
        );

        let output = scratch.spakky_with(
            &["image", "--project", "shop", "--json"],
            &[("SPAKKY_DOCKER", &engine)],
        );

        let report = stdout_json(&output);
        assert!(output.status.success(), "{}", stderr(&output));
        assert_eq!(report["built"], true);
        assert_eq!(report["pushed"], false);
        assert_eq!(
            scratch.read("docker.log"),
            format!(
                "{}|build --tag shop:1.2.3 .\n",
                scratch.path("shop").display()
            )
        );
        // What the engine prints goes to stderr: stdout holds the JSON alone.
        assert!(stderr(&output).contains("building"));
        assert!(scratch.path("shop/Dockerfile").exists());
    }

    #[test]
    fn image_with_tag_push_and_podman_expect_build_then_push() {
        let scratch = Scratch::new("image-push");
        project(&scratch, "module", "shop.main");
        scratch.write("uv.lock", "version = 1\n");
        let engine = scratch.fake("docker", 0);

        let output = scratch.spakky_with(
            &[
                "image",
                "--tag",
                "registry.test/shop:dev",
                "--push",
                "--engine",
                "podman",
                "--json",
            ],
            &[("SPAKKY_DOCKER", &engine)],
        );

        let report = stdout_json(&output);
        assert_eq!(report["engine"], "podman");
        assert_eq!(report["pushed"], true);
        assert_eq!(
            scratch.read("docker.log"),
            "build --tag registry.test/shop:dev .\npush registry.test/shop:dev\n"
        );
    }

    #[test]
    fn image_with_an_existing_dockerfile_expect_it_built_without_a_lock() {
        let scratch = Scratch::new("image-own-build");
        scratch.write("pyproject.toml", "[project]\nname = \"shop\"\n");
        scratch.write("Dockerfile", "FROM scratch\n");
        let engine = scratch.fake("docker", 0);

        let output = scratch.spakky_with(&["image"], &[("SPAKKY_DOCKER", &engine)]);

        assert!(output.status.success(), "{}", stderr(&output));
        assert_eq!(stdout(&output), "Built shop:latest with docker\n");
        assert_eq!(scratch.read("docker.log"), "build --tag shop:latest .\n");
        assert_eq!(scratch.read("Dockerfile"), "FROM scratch\n");
    }

    #[test]
    fn image_when_the_build_fails_expect_failure_and_no_push() {
        let scratch = Scratch::new("image-fails");
        project(&scratch, "module", "shop.main");
        scratch.write("uv.lock", "version = 1\n");
        let engine = scratch.fake("docker", 4);

        let output = scratch.spakky_with(
            &["image", "--push", "--json"],
            &[("SPAKKY_DOCKER", &engine)],
        );

        assert_eq!(output.status.code(), Some(FAILURE_EXIT_CODE));
        assert_eq!(stdout_json(&output)["error"]["kind"], "failure");
        assert!(stderr(&output).contains("build --tag shop:1.2.3 .` failed"));
        assert_eq!(scratch.read("docker.log"), "build --tag shop:1.2.3 .\n");
    }

    #[test]
    fn image_without_the_engine_expect_failure_that_says_how_to_go_on() {
        let scratch = Scratch::new("image-no-engine");
        project(&scratch, "module", "shop.main");
        scratch.write("uv.lock", "version = 1\n");
        let missing = scratch.path("no-such-engine");

        let output = scratch.spakky_with(&["image"], &[("SPAKKY_DOCKER", &missing)]);

        let message = stderr(&output);
        assert_eq!(output.status.code(), Some(FAILURE_EXIT_CODE));
        assert!(message.contains("was not found"), "{message}");
        assert!(message.contains("--no-build"), "{message}");
    }

    #[test]
    fn image_without_a_lock_expect_failure_before_anything_is_written_or_built() {
        let scratch = Scratch::new("image-no-lock");
        project(&scratch, "module", "shop.main");
        let engine = scratch.fake("docker", 0);

        let output = scratch.spakky_with(&["image"], &[("SPAKKY_DOCKER", &engine)]);

        assert_eq!(output.status.code(), Some(FAILURE_EXIT_CODE));
        assert!(stderr(&output).contains("Run `uv lock` first"));
        assert!(!scratch.path("Dockerfile").exists());
        assert!(!scratch.path("docker.log").exists());
    }
}

#[test]
fn image_with_an_empty_tag_expect_usage_failure_and_nothing_written() {
    let scratch = Scratch::new("image-empty-tag");
    project(&scratch, "asgi", "shop.main:api");

    for tag in ["", "  "] {
        let output = scratch.spakky(&["image", "--no-build", "--tag", tag]);

        assert_eq!(output.status.code(), Some(2), "'{tag}'");
        assert!(!scratch.path("Dockerfile").exists(), "'{tag}'");
    }
}
