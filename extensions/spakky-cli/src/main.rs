//! The `spakky` command line.
//!
//! `serve`, `pods`, `events`, `check`, `routes` and `info` analyze a project;
//! `catalog`, `init`, `add`, `remove` and `generate` create and change one;
//! `run`, `test` and `image` start it, its tests and its image build. Every
//! command but `serve` and `test` can print its result as JSON.

use std::io::IsTerminal;
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::time::Instant;

use clap::{ArgAction, Args, Parser, Subcommand};
use serde::Serialize;
use serde_json::json;
use spakky_cli::catalog::{Catalog, Package};
use spakky_cli::check::{CheckReport, check};
use spakky_cli::container::{ENGINES, Engine};
use spakky_cli::events::EventFlow;
use spakky_cli::failure::Failure;
use spakky_cli::generate::{GenerateOptions, GenerateReport, generate};
use spakky_cli::image::{ImageOptions, ImageReport, image};
use spakky_cli::info::{InfoReport, info};
use spakky_cli::init::{DEFAULT_PYTHON, InitOptions, InitReport, init};
use spakky_cli::listing::{Listing, Reach};
use spakky_cli::plugins::{AddReport, PluginOptions, RemoveReport, add, remove};
use spakky_cli::pods::PodGraph;
use spakky_cli::projects::Projects;
use spakky_cli::prompt::{Prompt, Terminal};
use spakky_cli::routes::{RoutesReport, routes};
use spakky_cli::run::{Launch, RunOptions, absolute, launch, test};
use spakky_cli::server;
use spakky_cli::source::load;
use spakky_cli::symbols::SymbolTable;
use spakky_cli::templates::Templates;
use spakky_cli::uv::{self, Uv};

/// Command line of the Spakky framework: create projects, manage plugins,
/// generate code, run and check a project, and analyze pod injection and event flow.
#[derive(Parser)]
#[command(name = "spakky", version, arg_required_else_help = true)]
struct Cli {
    /// Write how long each step of `pods` and `events` took to stderr.
    ///
    /// Accepted before and after the command and more than once, as the
    /// command line of 0.3.0 did; the other commands ignore it.
    #[arg(long, global = true, hide = true, action = ArgAction::Count)]
    timings: u8,
    /// Do not download the plugin list: use the cached copy, or the built-in list
    ///
    /// `catalog`, `init`, `add` and `remove` read the list of plugins that is
    /// published online, at most once a day. The environment variable
    /// SPAKKY_OFFLINE does the same as this flag.
    #[arg(long, global = true)]
    offline: bool,
    #[command(subcommand)]
    command: Command,
}

#[derive(Subcommand)]
enum Command {
    /// Run the language server on standard input and output
    Serve,
    /// Print the pods of a project and what is injected where, as JSON
    #[command(after_help = TIMINGS_HELP)]
    Pods(Analysis),
    /// Print the event flow of a project, as JSON
    #[command(after_help = TIMINGS_HELP)]
    Events(Analysis),
    /// List the plugins, project templates and generate kinds
    Catalog(CatalogArguments),
    /// Create a new project
    Init(InitArguments),
    /// Add plugins to a project
    Add(PluginArguments),
    /// Remove plugins from a project
    Remove(PluginArguments),
    /// Generate a class of a kind, with its test
    #[command(visible_alias = "g")]
    Generate(GenerateArguments),
    /// Start the application of a project
    Run(RunArguments),
    /// Run the tests of a project
    Test(TestArguments),
    /// Report the problems of pod injection and event flow; fails when there is an error
    Check(CheckArguments),
    /// Show the tools and the framework packages of a project
    Info(InfoArguments),
    /// List the entry points of a project: routes, rpcs, commands, event and task handlers
    Routes(RoutesArguments),
    /// Build the container image of a project
    Image(ImageArguments),
}

#[derive(Args)]
struct Analysis {
    /// Directory to analyze
    root: PathBuf,
}

/// The global `--timings` is hidden from the commands it does nothing for.
const TIMINGS_HELP: &str = "Also:\n      --timings  Write how long each step took to stderr";

#[derive(Args)]
struct CatalogArguments {
    /// Project directory: also list the plugins installed in its environment
    #[arg(long, value_name = "DIR")]
    project: Option<PathBuf>,
    /// Print the catalog as JSON
    #[arg(long)]
    json: bool,
}

#[derive(Args)]
struct InitArguments {
    /// Project name; also the name of the directory that is created
    name: Option<String>,
    /// Project template (see `spakky catalog`)
    #[arg(long, short)]
    template: Option<String>,
    /// Plugin to add; repeat for more than one
    #[arg(long = "plugin", short, value_name = "PLUGIN")]
    plugins: Vec<String>,
    /// Python package name under src/ [default: the project name in snake_case]
    #[arg(long)]
    package: Option<String>,
    /// Python version of the project
    #[arg(long, default_value = DEFAULT_PYTHON)]
    python: String,
    /// Directory to create the project directory in
    #[arg(long = "dir", value_name = "DIR", default_value = ".")]
    directory: PathBuf,
    /// Only write the files: do not run uv, and require dependencies without versions
    #[arg(long)]
    no_sync: bool,
    /// Accept a project directory that is not empty; existing files are never overwritten
    #[arg(long)]
    force: bool,
    /// Also write a Dockerfile and a .dockerignore (see `spakky image`)
    #[arg(long)]
    docker: bool,
    /// Only list the files and dependencies of the project: write nothing, do not run uv
    #[arg(long)]
    dry_run: bool,
    /// With --dry-run --json: also print the content of every file
    #[arg(long, requires = "dry_run", requires = "json")]
    contents: bool,
    /// Print the result as JSON
    #[arg(long)]
    json: bool,
}

#[derive(Args)]
struct PluginArguments {
    /// Plugin names (see `spakky catalog`)
    #[arg(required = true, value_name = "PLUGIN")]
    plugins: Vec<String>,
    /// Project directory
    #[arg(long, value_name = "DIR", default_value = ".")]
    project: PathBuf,
    /// Only edit pyproject.toml and .env.example: do not run uv
    #[arg(long)]
    no_sync: bool,
    /// Print the result as JSON
    #[arg(long)]
    json: bool,
}

#[derive(Args)]
struct GenerateArguments {
    /// What to generate (see `spakky catalog`)
    kind: String,
    /// Name, as PascalCase, snake_case or kebab-case
    name: String,
    /// Project directory
    #[arg(long, value_name = "DIR", default_value = ".")]
    project: PathBuf,
    /// Directory to write into, relative to the project, instead of the kind's own
    #[arg(long, value_name = "DIR")]
    path: Option<String>,
    /// Do not write the test file
    #[arg(long)]
    no_test: bool,
    /// Do not sort imports and format the written files with the project's ruff
    #[arg(long)]
    no_format: bool,
    /// Only list the files that would be written
    #[arg(long)]
    dry_run: bool,
    /// Print the result as JSON
    #[arg(long)]
    json: bool,
}

#[derive(Args)]
struct RunArguments {
    /// Project directory
    #[arg(long, value_name = "DIR", default_value = ".")]
    project: PathBuf,
    /// Start the application again when a source file changes
    #[arg(long)]
    watch: bool,
    /// Address to listen on (run kind `asgi`)
    #[arg(long)]
    host: Option<String>,
    /// Port to listen on (run kind `asgi`)
    #[arg(long)]
    port: Option<u16>,
    /// File of environment variables [default: .env of the project, if it exists]
    #[arg(long, value_name = "FILE")]
    env_file: Option<PathBuf>,
    /// Run kind, instead of `[tool.spakky.run] kind` (see `spakky catalog`)
    #[arg(long)]
    kind: Option<String>,
    /// Run target, instead of `[tool.spakky.run] target`
    #[arg(long)]
    target: Option<String>,
    /// Print the command instead of running it
    #[arg(long)]
    print: bool,
    /// With --print: print the command as JSON
    #[arg(long, requires = "print")]
    json: bool,
    /// Arguments passed on to the application
    #[arg(last = true, value_name = "ARGS")]
    arguments: Vec<String>,
}

#[derive(Args)]
struct TestArguments {
    /// Project directory
    #[arg(long, value_name = "DIR", default_value = ".")]
    project: PathBuf,
    /// Run the tests again when a source file changes
    #[arg(long)]
    watch: bool,
    /// Arguments passed on to pytest
    #[arg(last = true, value_name = "ARGS")]
    arguments: Vec<String>,
}

#[derive(Args)]
struct CheckArguments {
    /// Directory to analyze
    #[arg(default_value = ".")]
    root: PathBuf,
    /// Fail on warnings too
    #[arg(long)]
    strict: bool,
    /// Print the diagnostics as JSON
    #[arg(long)]
    json: bool,
}

#[derive(Args)]
struct InfoArguments {
    /// Project directory
    #[arg(long, value_name = "DIR", default_value = ".")]
    project: PathBuf,
    /// Print the result as JSON
    #[arg(long)]
    json: bool,
}

#[derive(Args)]
struct RoutesArguments {
    /// Directory to analyze
    #[arg(default_value = ".")]
    root: PathBuf,
    /// Print the entry points as JSON
    #[arg(long)]
    json: bool,
}

#[derive(Args)]
struct ImageArguments {
    /// Project directory
    #[arg(long, value_name = "DIR", default_value = ".")]
    project: PathBuf,
    /// Image tag [default: <project name>:<version>]
    #[arg(long, short)]
    tag: Option<String>,
    /// Only write the Dockerfile and .dockerignore the project lacks
    #[arg(long)]
    no_build: bool,
    /// Container engine that builds the image
    #[arg(long, value_parser = ENGINES, default_value = ENGINES[0])]
    engine: String,
    /// Push the image to its registry after the build
    #[arg(long, conflicts_with = "no_build")]
    push: bool,
    /// Print the result as JSON
    #[arg(long)]
    json: bool,
}

fn main() -> ExitCode {
    let cli = Cli::parse();
    let timings = cli.timings > 0;
    let listing = Listing::from_environment(cli.offline);
    match cli.command {
        Command::Serve => match server::run() {
            Ok(()) => ExitCode::SUCCESS,
            Err(error) => {
                eprintln!("{error}");
                ExitCode::FAILURE
            }
        },
        Command::Pods(arguments) => analyze(&arguments, true, timings),
        Command::Events(arguments) => analyze(&arguments, false, timings),
        Command::Catalog(arguments) => finish(
            Catalog::resolve(&listing, Reach::Fetch, arguments.project.as_deref()),
            arguments.json,
            describe_catalog,
        ),
        Command::Init(arguments) => finish(
            run_init(&arguments, &listing),
            arguments.json,
            describe_init,
        ),
        Command::Add(arguments) => finish(
            Catalog::resolve(&listing, Reach::Fetch, Some(&arguments.project))
                .and_then(|catalog| add(&plugin_options(&arguments), &catalog, &Uv::locate())),
            arguments.json,
            describe_add,
        ),
        Command::Remove(arguments) => finish(
            Catalog::resolve(&listing, Reach::Fetch, Some(&arguments.project))
                .and_then(|catalog| remove(&plugin_options(&arguments), &catalog, &Uv::locate())),
            arguments.json,
            describe_remove,
        ),
        Command::Generate(arguments) => finish(
            run_generate(&arguments, &listing),
            arguments.json,
            describe_generate,
        ),
        Command::Run(arguments) => run_application(&arguments),
        Command::Test(arguments) => run_tests(&arguments),
        Command::Check(arguments) => {
            let strict = arguments.strict;
            finish_with(
                check(&arguments.root),
                arguments.json,
                CheckReport::describe,
                |report| {
                    if report.fails(strict) {
                        ExitCode::FAILURE
                    } else {
                        ExitCode::SUCCESS
                    }
                },
            )
        }
        Command::Info(arguments) => finish(
            Catalog::resolve(&listing, Reach::Cached, Some(&arguments.project))
                .and_then(|catalog| info(&arguments.project, &catalog, &Uv::locate())),
            arguments.json,
            InfoReport::describe,
        ),
        Command::Routes(arguments) => finish(
            routes(&arguments.root),
            arguments.json,
            RoutesReport::describe,
        ),
        Command::Image(arguments) => {
            finish(run_image(&arguments), arguments.json, ImageReport::describe)
        }
    }
}

/// `spakky run`: print the command, or become the application and end with its exit code.
fn run_application(arguments: &RunArguments) -> ExitCode {
    let options = RunOptions {
        project: arguments.project.clone(),
        kind: arguments.kind.clone(),
        target: arguments.target.clone(),
        host: arguments.host.clone(),
        port: arguments.port,
        env_file: arguments.env_file.clone(),
        watch: arguments.watch,
        arguments: arguments.arguments.clone(),
    };
    let planned = Catalog::load().and_then(|catalog| launch(&options, &catalog, &Uv::locate()));
    if arguments.print {
        return finish(planned, arguments.json, |launch: &Launch| {
            launch.shown() + "\n"
        });
    }
    exit_as(planned.and_then(|launch| launch.invocation().supervise(launch.watched(), uv::MISSING)))
}

/// `spakky test`: become `pytest` and end with its exit code.
fn run_tests(arguments: &TestArguments) -> ExitCode {
    exit_as(
        test(&arguments.project, &arguments.arguments, &Uv::locate()).and_then(|invocation| {
            let watched = if arguments.watch {
                Some(absolute(&arguments.project)?)
            } else {
                None
            };
            invocation.supervise(watched.as_deref(), uv::MISSING)
        }),
    )
}

/// End with the exit code of the program a command became, or with its own failure.
fn exit_as(ended: Result<u8, Failure>) -> ExitCode {
    match ended {
        Ok(code) => ExitCode::from(code),
        Err(failure) => {
            eprintln!("error: {failure}");
            ExitCode::from(failure.exit_code())
        }
    }
}

fn run_image(arguments: &ImageArguments) -> Result<ImageReport, Failure> {
    let options = ImageOptions {
        project: arguments.project.clone(),
        tag: arguments.tag.clone(),
        build: !arguments.no_build,
        push: arguments.push,
    };
    image(
        &options,
        &Catalog::load()?,
        &Templates::load()?,
        &Engine::locate(&arguments.engine),
    )
}

fn analyze(arguments: &Analysis, pods: bool, timings: bool) -> ExitCode {
    let root: &Path = &arguments.root;
    let started = Instant::now();
    let modules = match load(root, None) {
        Ok(modules) => modules,
        Err(error) => {
            eprintln!("{error}");
            return ExitCode::FAILURE;
        }
    };
    let parsed = started.elapsed();
    let table = SymbolTable::new(&modules);
    let indexed = started.elapsed();
    let output = if pods {
        let graph = PodGraph::analyze_within(&table, &Projects::read(root));
        {
            let findings: Vec<serde_json::Value> = graph
                .findings()
                .iter()
                .map(|finding| {
                    json!({
                        "place": finding.place,
                        "severity": finding.severity.name(),
                        "message": finding.message,
                    })
                })
                .collect();
            json!({"pods": graph.tree(), "findings": findings})
        }
    } else {
        EventFlow::analyze(&table).to_json()
    };
    let analyzed = started.elapsed();
    println!("{output:#}");
    if timings {
        eprintln!(
            "files {}  parse {:.3}s  symbols {:.3}s  analysis {:.3}s  total {:.3}s",
            modules.len(),
            parsed.as_secs_f64(),
            (indexed - parsed).as_secs_f64(),
            (analyzed - indexed).as_secs_f64(),
            analyzed.as_secs_f64(),
        );
    }
    ExitCode::SUCCESS
}

fn run_init(arguments: &InitArguments, listing: &Listing) -> Result<InitReport, Failure> {
    let catalog = Catalog::resolve(listing, Reach::Fetch, None)?;
    let (templates, uv) = (Templates::load()?, Uv::locate());
    let options = InitOptions {
        name: arguments.name.clone(),
        template: arguments.template.clone(),
        plugins: arguments.plugins.clone(),
        package: arguments.package.clone(),
        python: arguments.python.clone(),
        directory: arguments.directory.clone(),
        sync: !arguments.no_sync,
        force: arguments.force,
        docker: arguments.docker,
        dry_run: arguments.dry_run,
        contents: arguments.contents,
    };
    // Questions go to stderr, so only stdin and stderr have to be a terminal.
    let interactive = std::io::stdin().is_terminal() && std::io::stderr().is_terminal();
    let prompt: Option<&dyn Prompt> = if interactive { Some(&Terminal) } else { None };
    let report = init(&options, &catalog, &templates, &uv, prompt)?;
    let community: Vec<&str> = report
        .plugins
        .iter()
        .filter_map(|name| catalog.package(name))
        .filter(|package| package.is_community())
        .map(|package| package.package.as_str())
        .collect();
    if !community.is_empty() {
        eprintln!("warning: {}: {}", COMMUNITY_NOTICE, community.join(", "));
    }
    Ok(report)
}

/// What is said about a plugin that is not a package of the Spakky repository.
const COMMUNITY_NOTICE: &str = "community plugins, not verified by the Spakky project";

fn plugin_options(arguments: &PluginArguments) -> PluginOptions {
    PluginOptions {
        names: arguments.plugins.clone(),
        project: arguments.project.clone(),
        sync: !arguments.no_sync,
    }
}

fn run_generate(
    arguments: &GenerateArguments,
    listing: &Listing,
) -> Result<GenerateReport, Failure> {
    let catalog = Catalog::resolve(listing, Reach::Cached, Some(&arguments.project))?;
    let (templates, uv) = (Templates::load()?, Uv::locate());
    let options = GenerateOptions {
        kind: arguments.kind.clone(),
        name: arguments.name.clone(),
        project: arguments.project.clone(),
        path: arguments.path.clone(),
        test: !arguments.no_test,
        dry_run: arguments.dry_run,
        format: !arguments.no_format,
    };
    generate(&options, &catalog, &templates, &uv)
}

/// Print the result of a command, as JSON or as `describe` words it, and pick the exit code.
///
/// A failure goes to stderr; with `--json` it is also printed on stdout as `{"error": ...}`.
fn finish<T: Serialize>(
    result: Result<T, Failure>,
    as_json: bool,
    describe: impl Fn(&T) -> String,
) -> ExitCode {
    finish_with(result, as_json, describe, |_| ExitCode::SUCCESS)
}

/// [`finish`] for a command whose result decides the exit code, as `judge` reads it.
fn finish_with<T: Serialize>(
    result: Result<T, Failure>,
    as_json: bool,
    describe: impl Fn(&T) -> String,
    judge: impl Fn(&T) -> ExitCode,
) -> ExitCode {
    match result {
        Ok(report) if as_json => match serde_json::to_string_pretty(&report) {
            Ok(text) => {
                println!("{text}");
                judge(&report)
            }
            Err(error) => {
                eprintln!("error: {error}");
                ExitCode::FAILURE
            }
        },
        Ok(report) => {
            print!("{}", describe(&report));
            judge(&report)
        }
        Err(failure) => {
            if as_json {
                println!("{:#}", failure.to_json());
            }
            eprintln!("error: {failure}");
            ExitCode::from(failure.exit_code())
        }
    }
}

fn describe_catalog(catalog: &Catalog) -> String {
    let mut text = String::from("Templates (spakky init --template <name>)\n");
    for template in &catalog.templates {
        text += &format!("  {:<18} {}\n", template.name, template.description);
    }
    let (community, official): (Vec<&Package>, Vec<&Package>) = catalog
        .plugins
        .iter()
        .partition(|package| package.is_community());
    text += "\nPlugins (spakky add <name>)\n";
    text += &describe_packages(&official);
    if !community.is_empty() {
        text += "\nCommunity plugins, not verified by the Spakky project (spakky add <name>)\n";
        text += &describe_packages(&community);
    }
    text += "\nCore packages (spakky add <name>)\n";
    text += &describe_packages(&catalog.core.iter().collect::<Vec<_>>());
    text += "\nKinds (spakky generate <kind> <Name>)\n";
    for kind in &catalog.generate {
        text += &format!("  {:<18} {}\n", kind.name, kind.description);
    }
    text += "\nRun kinds ([tool.spakky.run] kind)\n";
    for run in &catalog.run {
        text += &format!("  {:<18} {}\n", run.kind, run.description);
    }
    text
}

fn describe_packages(packages: &[&Package]) -> String {
    packages
        .iter()
        .map(|package| {
            let service = package
                .needs_service
                .as_ref()
                .map(|service| format!(" (needs a running {service})"))
                .unwrap_or_default();
            format!(
                "  {:<18} {:<14} {}{service}\n",
                package.name, package.category, package.description
            )
        })
        .collect()
}

fn describe_init(report: &InitReport) -> String {
    if report.dry_run {
        let mut text = format!(
            "Would create {} ({} template) in {}\n",
            report.project, report.template, report.directory
        );
        text += &describe_files(&report.files);
        text += &describe_names("Dependencies", &report.dependencies);
        text += &describe_names("Development dependencies", &report.dev_dependencies);
        return text;
    }
    let mut text = format!(
        "Created {} ({} template) in {}\n",
        report.project, report.template, report.directory
    );
    text += &describe_files(&report.files);
    text += "\nNext:\n";
    text += &format!("  cd {}\n", report.directory);
    if !report.synced {
        text += "  uv sync\n";
    }
    text += "  uv run spakky test\n";
    text += "  uv run spakky run\n";
    text
}

fn describe_add(report: &AddReport) -> String {
    let mut text = describe_names("Added", &report.added);
    text += &describe_names("Already a dependency", &report.unchanged);
    text += &describe_names(
        "Community plugins, not verified by the Spakky project",
        &report.community,
    );
    text += &describe_names("Added to .env.example", &report.env);
    if !report.synced && !report.added.is_empty() {
        text += "Run `uv sync` to install.\n";
    }
    text
}

fn describe_remove(report: &RemoveReport) -> String {
    let mut text = describe_names("Removed", &report.removed);
    text += &describe_names("Not a dependency", &report.unchanged);
    text += &describe_names("Kept core packages", &report.kept_core);
    text += &describe_names("Removed from .env.example", &report.env);
    if !report.synced && !report.removed.is_empty() {
        text += "Run `uv sync` to uninstall.\n";
    }
    text
}

fn describe_generate(report: &GenerateReport) -> String {
    let verb = if report.dry_run {
        "Would create"
    } else {
        "Created"
    };
    format!(
        "{verb} {} {}\n{}",
        report.kind,
        report.name,
        describe_files(&report.files)
    )
}

fn describe_names(label: &str, names: &[String]) -> String {
    if names.is_empty() {
        String::new()
    } else {
        format!("{label}: {}\n", names.join(", "))
    }
}

fn describe_files(files: &[String]) -> String {
    files.iter().map(|file| format!("  {file}\n")).collect()
}
