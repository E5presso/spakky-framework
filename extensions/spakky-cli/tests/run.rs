//! `spakky run` and `spakky test`: the command line they build, and what a
//! fake `uv` shows about the arguments, the exit code and the signals they pass on.

mod support;

use serde_json::json;
use support::{Scratch, json as stdout_json, stderr, stdout};

const FAILURE_EXIT_CODE: i32 = 1;
const USAGE_EXIT_CODE: i32 = 2;

/// A project in the scratch directory itself that starts as `kind` with `target`.
fn project(scratch: &Scratch, run: Option<(&str, &str)>) {
    let mut manifest = String::from(
        "[project]\nname = \"shop\"\nversion = \"1.2.3\"\ndependencies = []\n\n\
         [tool.spakky]\npackage = \"shop\"\n",
    );
    if let Some((kind, target)) = run {
        manifest += &format!("\n[tool.spakky.run]\nkind = \"{kind}\"\ntarget = \"{target}\"\n");
    }
    scratch.write("pyproject.toml", &manifest);
}

fn root(scratch: &Scratch) -> String {
    scratch.root.display().to_string()
}

#[test]
fn run_print_of_an_asgi_project_expect_uvicorn_through_uv() {
    let scratch = Scratch::new("run-asgi");
    project(&scratch, Some(("asgi", "shop.main:api")));

    let as_text = scratch.spakky(&["run", "--print"]);
    let as_json = scratch.spakky(&["run", "--print", "--json"]);

    assert!(as_text.status.success(), "{}", stderr(&as_text));
    assert_eq!(stdout(&as_text), "uv run uvicorn shop.main:api\n");
    assert_eq!(
        stdout_json(&as_json),
        json!({
            "program": "uv",
            "args": ["run", "uvicorn", "shop.main:api"],
            "env_file": null,
            "project": "shop",
            "directory": root(&scratch),
            "run": {"kind": "asgi", "target": "shop.main:api"},
            "module": "uvicorn",
            "module_args": ["shop.main:api"],
        })
    );
}

#[test]
fn run_print_with_host_port_watch_and_arguments_expect_them_after_the_target() {
    let scratch = Scratch::new("run-options");
    project(&scratch, Some(("asgi", "shop.main:api")));

    let output = scratch.spakky(&[
        "run",
        "--print",
        "--json",
        "--host",
        "0.0.0.0",
        "--port",
        "9000",
        "--watch",
        "--",
        "--log-level",
        "debug",
    ]);

    let launch = stdout_json(&output);
    assert_eq!(
        launch["args"],
        json!([
            "run",
            "uvicorn",
            "shop.main:api",
            "--host",
            "0.0.0.0",
            "--port",
            "9000",
            "--reload",
            "--log-level",
            "debug"
        ])
    );
    assert_eq!(
        launch["module_args"],
        json!([
            "shop.main:api",
            "--host",
            "0.0.0.0",
            "--port",
            "9000",
            "--reload",
            "--log-level",
            "debug"
        ])
    );
}

#[test]
fn run_print_of_celery_and_module_projects_expect_their_programs() {
    let worker = Scratch::new("run-celery");
    project(&worker, Some(("celery", "shop.main:celery")));
    let cli = Scratch::new("run-module");
    project(&cli, Some(("module", "shop.main")));

    let celery = stdout_json(&worker.spakky(&["run", "--print", "--json"]));
    let module = stdout_json(&cli.spakky(&[
        "run",
        "--print",
        "--json",
        "--watch",
        "--",
        "greetings",
        "greet",
    ]));

    assert_eq!(
        celery["args"],
        json!(["run", "celery", "-A", "shop.main:celery", "worker"])
    );
    assert_eq!(celery["module"], "celery");
    assert_eq!(
        celery["module_args"],
        json!(["-A", "shop.main:celery", "worker"])
    );
    // `--watch` adds nothing for these kinds: `spakky` itself restarts the program.
    assert_eq!(
        module["args"],
        json!(["run", "python", "-m", "shop.main", "greetings", "greet"])
    );
    assert_eq!(module["module"], "shop.main");
    assert_eq!(module["module_args"], json!(["greetings", "greet"]));
}

#[test]
fn run_print_with_env_files_expect_dot_env_by_default_and_the_given_file_otherwise() {
    let scratch = Scratch::new("run-env");
    project(&scratch, Some(("module", "shop.main")));
    scratch.write(".env", "A=1\n");
    scratch.write("settings/staging.env", "A=2\n");

    let default = stdout_json(&scratch.spakky(&["run", "--print", "--json"]));
    let given = stdout_json(&scratch.spakky(&[
        "run",
        "--print",
        "--json",
        "--env-file",
        "settings/staging.env",
    ]));
    let missing = scratch.spakky(&["run", "--print", "--env-file", "nowhere.env"]);

    let dot_env = scratch.path(".env").display().to_string();
    let staging = scratch.path("settings/staging.env").display().to_string();
    assert_eq!(default["env_file"], dot_env);
    assert_eq!(
        default["args"],
        json!(["run", "--env-file", dot_env, "python", "-m", "shop.main"])
    );
    assert_eq!(given["env_file"], staging);
    assert_eq!(given["args"][2], staging);
    assert_eq!(missing.status.code(), Some(USAGE_EXIT_CODE));
    assert!(stderr(&missing).contains("nowhere.env does not exist"));
}

#[test]
fn run_print_with_kind_and_target_expect_the_table_overridden() {
    let scratch = Scratch::new("run-override");
    project(&scratch, Some(("asgi", "shop.main:api")));
    let bare = Scratch::new("run-override-bare");
    project(&bare, None);

    let other_target = scratch.spakky(&["run", "--print", "--target", "shop.admin:api"]);
    let other_kind = bare.spakky(&[
        "run",
        "--print",
        "--kind",
        "module",
        "--target",
        "shop.tool",
    ]);

    assert_eq!(stdout(&other_target), "uv run uvicorn shop.admin:api\n");
    assert_eq!(stdout(&other_kind), "uv run python -m shop.tool\n");
}

#[test]
fn run_print_with_project_option_expect_that_directory() {
    let scratch = Scratch::new("run-project");
    scratch.write(
        "services/shop/pyproject.toml",
        "[project]\nname = \"shop\"\n\n[tool.spakky.run]\nkind = \"module\"\ntarget = \"shop.main\"\n",
    );

    let launch =
        stdout_json(&scratch.spakky(&["run", "--print", "--json", "--project", "services/shop"]));

    assert_eq!(
        launch["directory"],
        scratch.path("services/shop").display().to_string()
    );
}

#[test]
fn run_without_run_table_expect_failure_that_says_what_to_write() {
    let scratch = Scratch::new("run-unconfigured");
    project(&scratch, None);

    let output = scratch.spakky(&["run"]);
    let as_json = scratch.spakky(&["run", "--print", "--json"]);

    let message = stderr(&output);
    assert_eq!(output.status.code(), Some(FAILURE_EXIT_CODE));
    assert!(
        message.contains("does not say how the application starts"),
        "{message}"
    );
    assert!(
        message.contains(
            "[tool.spakky.run]\nkind = \"asgi\"  # asgi, celery, module\ntarget = \"<module>:<attribute>\""
        ),
        "{message}"
    );
    assert!(message.contains("--kind and --target"), "{message}");
    assert_eq!(stdout_json(&as_json)["error"]["kind"], "failure");
}

#[test]
fn run_with_arguments_that_cannot_be_carried_out_expect_exit_code_2() {
    let scratch = Scratch::new("run-usage");
    project(&scratch, Some(("module", "shop.main")));

    for (arguments, message) in [
        (
            &["run", "--print", "--port", "8000"][..],
            "only apply to the run kind 'asgi'",
        ),
        (
            &["run", "--print", "--kind", "wsgi"],
            "unknown run kind 'wsgi' (did you mean 'asgi'?)",
        ),
        (&["run", "--json"], "--print"),
        (&["run", "--port", "http"], "invalid value 'http'"),
    ] {
        let output = scratch.spakky(arguments);

        assert_eq!(output.status.code(), Some(USAGE_EXIT_CODE), "{arguments:?}");
        assert!(stderr(&output).contains(message), "{}", stderr(&output));
        assert!(stdout(&output).is_empty(), "{arguments:?}");
    }
}

#[test]
fn run_outside_a_project_expect_failure_that_names_the_project_option() {
    let scratch = Scratch::new("run-nowhere");

    let output = scratch.spakky(&["run"]);

    assert_eq!(output.status.code(), Some(FAILURE_EXIT_CODE));
    assert!(stderr(&output).contains("pass --project <dir>"));
}

#[cfg(unix)]
mod with_a_fake_uv {
    use std::path::Path;
    use std::process::{Child, Command, Stdio};
    use std::time::{Duration, Instant};

    use super::*;

    /// How long a fake `uv` is given to start; far more than it needs.
    const START_TIMEOUT: Duration = Duration::from_secs(30);
    const POLL: Duration = Duration::from_millis(10);

    #[test]
    fn run_expect_uv_started_in_the_project_and_its_exit_code_returned() {
        let scratch = Scratch::new("run-fake");
        scratch.write(
            "shop/pyproject.toml",
            "[project]\nname = \"shop\"\n\n[tool.spakky.run]\nkind = \"asgi\"\ntarget = \"shop.main:api\"\n",
        );
        let uv = scratch.script(
            "uv",
            &format!(
                "echo \"$PWD|$@\" >> '{}'\nexit 3\n",
                scratch.path("uv.log").display()
            ),
        );

        let output = scratch.spakky_with(
            &[
                "run",
                "--project",
                "shop",
                "--port",
                "8080",
                "--",
                "--workers",
                "2",
            ],
            &[("SPAKKY_UV", &uv)],
        );

        assert_eq!(output.status.code(), Some(3));
        assert_eq!(
            scratch.read("uv.log"),
            format!(
                "{}|run uvicorn shop.main:api --port 8080 --workers 2\n",
                scratch.path("shop").display()
            )
        );
    }

    #[test]
    fn run_expect_output_of_the_application_passed_through() {
        let scratch = Scratch::new("run-output");
        project(&scratch, Some(("module", "shop.main")));
        let uv = scratch.script("uv", "echo out\necho err >&2\nexit 0\n");

        let output = scratch.spakky_with(&["run"], &[("SPAKKY_UV", &uv)]);

        assert!(output.status.success());
        assert_eq!(stdout(&output), "out\n");
        assert_eq!(stderr(&output), "err\n");
    }

    #[test]
    fn run_without_uv_expect_failure_that_says_to_install_it() {
        let scratch = Scratch::new("run-no-uv");
        project(&scratch, Some(("module", "shop.main")));
        let missing = scratch.path("no-such-uv");

        let output = scratch.spakky_with(&["run"], &[("SPAKKY_UV", &missing)]);

        assert_eq!(output.status.code(), Some(FAILURE_EXIT_CODE));
        assert!(
            stderr(&output).contains("was not found. Install uv"),
            "{}",
            stderr(&output)
        );
    }

    #[test]
    fn run_of_an_application_a_signal_ends_expect_128_plus_the_signal() {
        let scratch = Scratch::new("run-killed");
        project(&scratch, Some(("module", "shop.main")));
        let uv = scratch.script("uv", "kill -KILL $$\n");

        let output = scratch.spakky_with(&["run"], &[("SPAKKY_UV", &uv)]);

        assert_eq!(output.status.code(), Some(128 + 9));
    }

    /// Start `spakky <arguments>` with a fake `uv` that stays until a signal
    /// ends it, and wait until that `uv` is running.
    fn start_waiting(scratch: &Scratch, arguments: &[&str]) -> Child {
        let ready = scratch.path("ready");
        let uv = scratch.script(
            "uv",
            &format!(
                "trap 'exit 7' TERM\ntrap 'exit 9' INT\ntouch '{}'\nwhile :; do sleep 0.05; done\n",
                ready.display()
            ),
        );
        let child = Command::new(env!("CARGO_BIN_EXE_spakky"))
            .args(arguments)
            .current_dir(&scratch.root)
            .env("SPAKKY_UV", &uv)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
            .expect("start spakky");
        wait_for(&ready);
        child
    }

    fn wait_for(file: &Path) {
        let deadline = Instant::now() + START_TIMEOUT;
        while !file.exists() {
            assert!(
                Instant::now() < deadline,
                "{} never appeared",
                file.display()
            );
            std::thread::sleep(POLL);
        }
    }

    fn signal(child: &Child, name: &str) {
        let sent = Command::new("kill")
            .args([name, &child.id().to_string()])
            .status()
            .expect("run kill");
        assert!(sent.success());
    }

    #[test]
    fn run_told_to_terminate_expect_the_signal_passed_on_and_the_exit_code_of_the_application() {
        let scratch = Scratch::new("run-term");
        project(&scratch, Some(("module", "shop.main")));
        let mut child = start_waiting(&scratch, &["run"]);

        signal(&child, "-TERM");

        assert_eq!(child.wait().expect("wait for spakky").code(), Some(7));
    }

    /// Without a terminal on stdin nothing else delivers Ctrl+C to the application.
    #[test]
    fn run_interrupted_without_a_terminal_expect_the_interrupt_passed_on() {
        let scratch = Scratch::new("run-int");
        project(&scratch, Some(("module", "shop.main")));
        let mut child = start_waiting(&scratch, &["run"]);

        signal(&child, "-INT");

        assert_eq!(child.wait().expect("wait for spakky").code(), Some(9));
    }

    /// `uv run` keeps Ctrl+C to itself when stdin is a terminal and the
    /// application is in its process group: it takes the terminal to have
    /// delivered it. With `--watch` the terminal delivers it to `spakky` alone.
    #[test]
    fn run_watching_interrupted_with_a_terminal_on_stdin_expect_the_application_interrupted_once() {
        let scratch = Scratch::new("run-watch-int-terminal");
        project(&scratch, Some(("module", "shop.main")));
        let ready = scratch.path("ready");
        let interrupts = scratch.path("interrupts");
        // A `uv` that does not pass the interrupt on, and an application that counts them.
        let uv = scratch.script(
            "uv",
            &format!(
                "trap : INT\nsh -c 'trap \"echo interrupted >> {interrupts}; exit 0\" INT; touch {ready}; while :; do sleep 0.05; done'\nexit 0\n",
                interrupts = interrupts.display(),
                ready = ready.display()
            ),
        );
        let terminal = nix::pty::openpty(None, None).expect("open a pseudo terminal");
        let mut child = Command::new(env!("CARGO_BIN_EXE_spakky"))
            .args(["run", "--watch"])
            .current_dir(&scratch.root)
            .env("SPAKKY_UV", &uv)
            .stdin(Stdio::from(terminal.slave))
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
            .expect("start spakky");
        wait_for(&ready);

        signal(&child, "-INT");

        assert_eq!(child.wait().expect("wait for spakky").code(), Some(0));
        let counted = std::fs::read_to_string(&interrupts).expect("read the interrupts");
        assert_eq!(counted.lines().count(), 1);
    }

    fn alive(process: &str) -> bool {
        Command::new("kill")
            .args(["-0", process])
            .stderr(Stdio::null())
            .status()
            .expect("run kill")
            .success()
    }

    fn wait_until_gone(process: &str) {
        let deadline = Instant::now() + START_TIMEOUT;
        while alive(process) {
            assert!(
                Instant::now() < deadline,
                "process {process} is still there"
            );
            std::thread::sleep(POLL);
        }
    }

    /// `uv run` starts the application as a process of its own, and a worker
    /// that finishes its tasks first does not end when it is asked to. Killing
    /// `uv` alone would leave it running next to the one started in its place.
    #[test]
    fn run_watching_a_program_that_ignores_the_request_to_stop_expect_its_whole_group_killed_before_the_restart()
     {
        let scratch = Scratch::new("run-watch-group");
        project(&scratch, Some(("module", "shop.main")));
        let uv = scratch.script(
            "uv",
            "if [ -e first ]; then\n\
             trap 'exit 7' TERM\ntouch second\nwhile :; do sleep 0.05; done\nfi\n\
             touch first\ntrap '' TERM\n\
             sh -c 'trap \"\" TERM; echo $$ > application.pid; while :; do sleep 0.05; done' &\n\
             echo $$ > uv.pid\ntouch ready\nwhile :; do sleep 0.05; done\n",
        );
        let mut child = Command::new(env!("CARGO_BIN_EXE_spakky"))
            .args(["run", "--watch"])
            .current_dir(&scratch.root)
            .env("SPAKKY_UV", &uv)
            // The fake never stops when asked; the test does not wait five seconds for that.
            .env("SPAKKY_STOP_GRACE_MS", "100")
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
            .expect("start spakky");
        wait_for(&scratch.path("ready"));
        wait_for(&scratch.path("application.pid"));
        let leader = scratch.read("uv.pid").trim().to_owned();
        let application = scratch.read("application.pid").trim().to_owned();

        scratch.write("src/shop/changed.py", "");
        wait_for(&scratch.path("second"));
        wait_until_gone(&leader);
        wait_until_gone(&application);
        signal(&child, "-TERM");

        assert_eq!(child.wait().expect("wait for spakky").code(), Some(7));
    }

    /// A watched program is not in the foreground of the terminal, so nothing
    /// but `spakky` delivers Ctrl+C to it.
    #[test]
    fn run_watching_interrupted_expect_the_interrupt_passed_on() {
        let scratch = Scratch::new("run-watch-int");
        project(&scratch, Some(("module", "shop.main")));
        let mut child = start_waiting(&scratch, &["run", "--watch"]);

        signal(&child, "-INT");

        assert_eq!(child.wait().expect("wait for spakky").code(), Some(9));
    }

    #[test]
    fn test_expect_pytest_through_uv_with_arguments_and_its_exit_code() {
        let scratch = Scratch::new("test-fake");
        project(&scratch, None);
        let uv = scratch.fake("uv", 5);

        let output =
            scratch.spakky_with(&["test", "--", "-k", "greet", "-x"], &[("SPAKKY_UV", &uv)]);
        let plain = scratch.spakky_with(&["test"], &[("SPAKKY_UV", &uv)]);

        assert_eq!(output.status.code(), Some(5));
        assert_eq!(plain.status.code(), Some(5));
        assert_eq!(
            scratch.read("uv.log"),
            "run pytest -k greet -x\nrun pytest\n"
        );
    }

    #[test]
    fn test_with_project_option_expect_pytest_started_in_that_directory() {
        let scratch = Scratch::new("test-project");
        scratch.write("shop/pyproject.toml", "[project]\nname = \"shop\"\n");
        let uv = scratch.script(
            "uv",
            &format!("echo \"$PWD\" > '{}'\n", scratch.path("cwd").display()),
        );

        let output = scratch.spakky_with(&["test", "--project", "shop"], &[("SPAKKY_UV", &uv)]);

        assert!(output.status.success(), "{}", stderr(&output));
        assert_eq!(
            scratch.read("cwd").trim_end(),
            scratch.path("shop").display().to_string()
        );
    }

    #[test]
    fn test_watching_told_to_terminate_while_running_expect_exit_code_of_pytest() {
        let scratch = Scratch::new("test-watch-term");
        project(&scratch, None);
        let mut child = start_waiting(&scratch, &["test", "--watch"]);

        signal(&child, "-TERM");

        assert_eq!(child.wait().expect("wait for spakky").code(), Some(7));
    }

    /// With `--watch` the command stays after the tests end, until it is told to stop.
    #[test]
    fn test_watching_told_to_terminate_after_the_run_expect_143() {
        let scratch = Scratch::new("test-watch-idle");
        project(&scratch, None);
        let done = scratch.path("done");
        let uv = scratch.script("uv", &format!("touch '{}'\nexit 1\n", done.display()));
        let mut child = Command::new(env!("CARGO_BIN_EXE_spakky"))
            .args(["test", "--watch"])
            .current_dir(&scratch.root)
            .env("SPAKKY_UV", &uv)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::piped())
            .spawn()
            .expect("start spakky");
        wait_for(&done);
        // The line that says the run ended is written once `spakky` waits for changes.
        let mut line = String::new();
        std::io::BufRead::read_line(
            &mut std::io::BufReader::new(child.stderr.take().expect("stderr")),
            &mut line,
        )
        .expect("read stderr");

        signal(&child, "-TERM");

        assert!(
            line.contains("ended with exit code 1; waiting for changes"),
            "{line}"
        );
        assert_eq!(child.wait().expect("wait for spakky").code(), Some(143));
    }
}

#[test]
fn test_outside_a_project_expect_failure() {
    let scratch = Scratch::new("test-nowhere");

    let output = scratch.spakky(&["test"]);

    assert_eq!(output.status.code(), Some(FAILURE_EXIT_CODE));
    assert!(stderr(&output).contains("is not a Python project"));
}
