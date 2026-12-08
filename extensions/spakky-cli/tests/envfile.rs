//! Edits of `.env.example`: only the marked block of a package is added or cut.

mod support;

use spakky_cli::catalog::Catalog;
use spakky_cli::envfile::EnvFile;
use spakky_cli::plugins::{PluginOptions, remove};
use spakky_cli::uv::Uv;
use support::Scratch;

fn fastapi() -> spakky_cli::catalog::Package {
    Catalog::load()
        .expect("the catalog")
        .package("fastapi")
        .expect("fastapi is listed")
        .clone()
}

#[test]
fn environment_without_a_missing_block_expect_text_unchanged_byte_for_byte() {
    for text in ["FOO=1", "FOO=1\r\nBAR=2\r\n", "", "\n\n# note\n"] {
        assert_eq!(EnvFile::without(text, "spakky-fastapi"), text);
    }
}

#[test]
fn environment_with_an_unclosed_block_expect_nothing_removed() {
    let text = "A=1\n\n# >>> spakky-fastapi\n# SPAKKY_FASTAPI_DEBUG=false\nMINE=keep\n";

    assert_eq!(EnvFile::without(text, "spakky-fastapi"), text);
    // An end marker above the start marker does not close it either.
    let reversed = "# <<< spakky-fastapi\nA=1\n# >>> spakky-fastapi\nMINE=keep\n";
    assert_eq!(EnvFile::without(reversed, "spakky-fastapi"), reversed);
}

#[test]
fn environment_without_a_block_expect_only_the_block_and_its_blank_line_cut() {
    let text = "A=1\n\n# >>> spakky-fastapi\nX=1\n# <<< spakky-fastapi\n\n# mine\nB=2";

    assert_eq!(
        EnvFile::without(text, "spakky-fastapi"),
        "A=1\n\n# mine\nB=2"
    );
    assert_eq!(
        EnvFile::without(
            "# >>> spakky-fastapi\nX=1\n# <<< spakky-fastapi\n",
            "spakky-fastapi"
        ),
        ""
    );
}

#[test]
fn environment_with_carriage_returns_expect_them_kept_when_adding_and_removing() {
    let fastapi = fastapi();
    let added = EnvFile::with("A=1\r\n", &fastapi);

    assert!(added.starts_with("A=1\r\n\r\n# >>> spakky-fastapi\r\n"));
    assert!(!added.replace("\r\n", "").contains('\n'));
    assert_eq!(EnvFile::without(&added, "spakky-fastapi"), "A=1\r\n");
}

#[test]
fn environment_with_a_block_the_user_edited_expect_it_left_alone() {
    let fastapi = fastapi();
    let edited = "# >>> spakky-fastapi\nSPAKKY_FASTAPI_DEBUG=true\n# <<< spakky-fastapi\n";

    assert_eq!(EnvFile::with(edited, &fastapi), edited);
}

#[test]
fn remove_from_project_without_the_block_expect_file_untouched_and_no_variable_reported() {
    let scratch = Scratch::new("envfile");
    scratch.write(
        "pyproject.toml",
        "[project]\nname = \"app\"\ndependencies = [\"spakky-fastapi\"]\n",
    );
    scratch.write(".env.example", "FOO=1\r\nBAR=2");
    let options = PluginOptions {
        names: vec!["fastapi".to_owned()],
        project: scratch.root.clone(),
        sync: false,
    };

    let report = remove(
        &options,
        &Catalog::load().expect("the catalog"),
        &Uv::locate(),
    )
    .expect("remove fastapi");

    assert_eq!(report.removed, ["spakky-fastapi"]);
    assert!(report.env.is_empty());
    assert_eq!(scratch.read(".env.example"), "FOO=1\r\nBAR=2");
}
