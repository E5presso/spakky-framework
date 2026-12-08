//! Which changed files start a watched program again.

use std::path::Path;

use spakky_cli::watch::{adopts, restarts, watches};

#[test]
fn restarts_expect_sources_and_project_files_restart() {
    for path in [
        "src/shop/main.py",
        "src/shop/application/usecases/greet_use_case.py",
        "tests/test_greet.py",
        "main.py",
        "pyproject.toml",
        "uv.lock",
        ".env",
        ".env.local",
        "./src/shop/main.py",
    ] {
        assert!(restarts(Path::new(path)), "{path}");
    }
}

#[test]
fn restarts_expect_installed_generated_and_hidden_files_ignored() {
    for path in [
        ".venv/lib/python3.12/site-packages/fastapi/routing.py",
        "venv/lib/site.py",
        ".git/hooks/pre-commit.py",
        "src/shop/__pycache__/main.cpython-312.pyc",
        "src/shop/__pycache__/main.py",
        ".pytest_cache/v/cache/lastfailed",
        ".ruff_cache/0.1/content.py",
        "node_modules/tool/setup.py",
        "build/lib/shop/main.py",
        "dist/shop/main.py",
        "src/.hidden/main.py",
    ] {
        assert!(!restarts(Path::new(path)), "{path}");
    }
}

#[test]
fn restarts_expect_files_that_are_not_sources_ignored() {
    for path in [
        "README.md",
        "src/shop/main.pyc",
        "src/shop/main.py~",
        "src/shop/.main.py.swp",
        "src/shop/.#main.py",
        "src/shop/data.json",
        "ruff.toml",
        "report.log",
        "src/shop",
        "",
        "../outside/main.py",
        "/absolute/main.py",
    ] {
        assert!(!restarts(Path::new(path)), "{path}");
    }
}

#[test]
fn watches_expect_source_directories_only() {
    for name in ["src", "tests", "shop", "docs"] {
        assert!(watches(name), "{name}");
    }
    for name in [
        ".venv",
        ".git",
        ".pytest_cache",
        "venv",
        "node_modules",
        "__pycache__",
        "build",
        "dist",
    ] {
        assert!(!watches(name), "{name}");
    }
}

#[test]
fn adopts_expect_only_new_watched_directories_directly_in_the_project() {
    for adopted in ["workers", "src", "tests"] {
        assert!(adopts(Path::new(adopted)), "{adopted}");
    }
    for ignored in [
        ".venv",
        ".git",
        "__pycache__",
        "node_modules",
        "dist",
        "src/shop",
        "workers/jobs",
        "",
        "../elsewhere",
    ] {
        assert!(!adopts(Path::new(ignored)), "{ignored}");
    }
}
