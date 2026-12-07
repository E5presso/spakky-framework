//! Which application's container holds the pods of which project.

use std::fs;
use std::path::PathBuf;

use spakky_analyzer::projects::Projects;

fn workspace(label: &str, files: &[(&str, &str)]) -> PathBuf {
    let root = std::env::temp_dir().join(format!(
        "spakky-analyzer-projects-{label}-{}",
        std::process::id()
    ));
    for (directory, text) in files {
        fs::create_dir_all(root.join(directory)).expect("create a project directory");
        fs::write(root.join(directory).join("pyproject.toml"), text).expect("write a project file");
    }
    root
}

#[test]
fn read_expect_applications_built_from_the_projects_they_depend_on() {
    let root = workspace(
        "layers",
        &[
            ("", "[project]\nname = \"workspace\"\n"),
            ("libs/kernel", "[project]\nname = \"shop.kernel\"\n"),
            (
                "libs/common",
                "[project]\nname = \"shop-common\"\ndependencies = [\"shop_kernel==1.0\", \"httpx\"]\n",
            ),
            (
                "apps/billing",
                "[project]\nname = \"billing\"\ndependencies = [\"shop-common\"]\n",
            ),
            (
                "apps/audit",
                "[project]\nname = \"audit\"\n[project.optional-dependencies]\nfull = [\"SHOP-KERNEL>=1\"]\n",
            ),
            ("node_modules/pkg", "[project]\nname = \"ignored\"\n"),
        ],
    );
    let projects = Projects::read(&root);
    fs::remove_dir_all(&root).expect("remove the workspace");

    assert_eq!(projects.applications_of("apps/billing"), ["apps/billing"]);
    assert_eq!(projects.applications_of("libs/common"), ["apps/billing"]);
    assert_eq!(
        projects.applications_of("libs/kernel"),
        ["apps/audit", "apps/billing"]
    );
    assert!(projects.applications_of("scripts").is_empty());
    assert!(projects.applications_of("node_modules/pkg").is_empty());

    assert!(projects.holds("apps/billing", "libs/kernel"));
    assert!(projects.holds("apps/audit", "libs/kernel"));
    assert!(!projects.holds("apps/audit", "libs/common"));
    assert!(!projects.holds("apps/audit", "apps/billing"));
    // 어느 프로젝트에도 들지 않는 파일은 모든 컨테이너에 들 수 있다고 본다.
    assert!(projects.holds("apps/audit", "scripts"));
    assert!(projects.holds("scripts", "apps/billing"));
}

#[test]
fn read_with_unreadable_dependencies_expect_no_project() {
    let root = workspace(
        "broken",
        &[
            ("apps/broken", "[project\nname ="),
            ("apps/tool", "[tool.poetry]\nname = \"tool\"\n"),
            (
                "apps/dynamic",
                "[project]\nname = \"dynamic\"\ndynamic = [\"version\", \"dependencies\"]\n",
            ),
            (
                "apps/extras",
                "[project]\nname = \"extras\"\ndynamic = [\"optional-dependencies\"]\n",
            ),
            (
                "apps/odd",
                "[project]\nname = \"odd\"\ndynamic = [\"version\"]\ndependencies = [1, \"\", \" missing-project\"]\n",
            ),
            (
                "tests/e2e",
                "[project]\nname = \"e2e\"\ndependencies = [\"odd\"]\n",
            ),
        ],
    );
    let projects = Projects::read(&root);
    fs::remove_dir_all(&root).expect("remove the workspace");

    for unknown in [
        "apps/broken",
        "apps/tool",
        "apps/dynamic",
        "apps/extras",
        "tests/e2e",
    ] {
        assert!(projects.applications_of(unknown).is_empty(), "{unknown}");
        assert!(projects.holds("apps/odd", unknown), "{unknown}");
    }
    assert_eq!(projects.applications_of("apps/odd"), ["apps/odd"]);
}

#[test]
fn read_with_projects_that_depend_on_each_other_expect_no_application() {
    let root = workspace(
        "cycle",
        &[
            (
                "left",
                "[project]\nname = \"left\"\ndependencies = [\"right\"]\n",
            ),
            (
                "right",
                "[project]\nname = \"right\"\ndependencies = [\"left\"]\n",
            ),
        ],
    );
    let projects = Projects::read(&root);
    fs::remove_dir_all(&root).expect("remove the workspace");

    assert!(projects.applications_of("left").is_empty());
    assert!(projects.applications_of("right").is_empty());
}

#[test]
fn read_without_the_directory_expect_no_projects() {
    let projects = Projects::read(&std::env::temp_dir().join("spakky-analyzer-projects-absent"));

    assert!(projects.applications_of("apps/billing").is_empty());
}
