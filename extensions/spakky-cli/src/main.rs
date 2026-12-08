//! The `spakky` command line.
//!
//! `serve`, `pods` and `events` analyze a project; `catalog`, `init`, `add`,
//! `remove` and `generate` create and change one. Every command but `serve`
//! can print its result as JSON.

use std::io::IsTerminal;
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::time::Instant;

use clap::{ArgAction, Args, Parser, Subcommand};
use serde::Serialize;
use serde_json::json;
use spakky_cli::catalog::{Catalog, Package};
use spakky_cli::events::EventFlow;
use spakky_cli::failure::Failure;
use spakky_cli::generate::{GenerateOptions, GenerateReport, generate};
use spakky_cli::init::{DEFAULT_PYTHON, InitOptions, InitReport, init};
use spakky_cli::plugins::{AddReport, PluginOptions, RemoveReport, add, remove};
use spakky_cli::pods::PodGraph;
use spakky_cli::projects::Projects;
use spakky_cli::prompt::{Prompt, Terminal};
use spakky_cli::server;
use spakky_cli::source::load;
use spakky_cli::symbols::SymbolTable;
use spakky_cli::templates::Templates;
use spakky_cli::uv::Uv;

/// Command line of the Spakky framework: create projects, manage plugins,
/// generate code and analyze pod injection and event flow.
#[derive(Parser)]
#[command(name = "spakky", version, arg_required_else_help = true)]
struct Cli {
    /// Write how long each step of `pods` and `events` took to stderr.
    ///
    /// Accepted before and after the command and more than once, as the
    /// command line of 0.3.0 did; the other commands ignore it.
    #[arg(long, global = true, hide = true, action = ArgAction::Count)]
    timings: u8,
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

fn main() -> ExitCode {
    let cli = Cli::parse();
    let timings = cli.timings > 0;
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
        Command::Catalog(arguments) => finish(Catalog::load(), arguments.json, describe_catalog),
        Command::Init(arguments) => finish(run_init(&arguments), arguments.json, describe_init),
        Command::Add(arguments) => finish(
            scaffolding()
                .and_then(|(catalog, _, uv)| add(&plugin_options(&arguments), &catalog, &uv)),
            arguments.json,
            describe_add,
        ),
        Command::Remove(arguments) => finish(
            scaffolding()
                .and_then(|(catalog, _, uv)| remove(&plugin_options(&arguments), &catalog, &uv)),
            arguments.json,
            describe_remove,
        ),
        Command::Generate(arguments) => {
            finish(run_generate(&arguments), arguments.json, describe_generate)
        }
    }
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

/// What the scaffolding commands work with.
fn scaffolding() -> Result<(Catalog, Templates, Uv), Failure> {
    Ok((Catalog::load()?, Templates::load()?, Uv::locate()))
}

fn run_init(arguments: &InitArguments) -> Result<InitReport, Failure> {
    let (catalog, templates, uv) = scaffolding()?;
    let options = InitOptions {
        name: arguments.name.clone(),
        template: arguments.template.clone(),
        plugins: arguments.plugins.clone(),
        package: arguments.package.clone(),
        python: arguments.python.clone(),
        directory: arguments.directory.clone(),
        sync: !arguments.no_sync,
        force: arguments.force,
    };
    // Questions go to stderr, so only stdin and stderr have to be a terminal.
    let interactive = std::io::stdin().is_terminal() && std::io::stderr().is_terminal();
    let prompt: Option<&dyn Prompt> = if interactive { Some(&Terminal) } else { None };
    init(&options, &catalog, &templates, &uv, prompt)
}

fn plugin_options(arguments: &PluginArguments) -> PluginOptions {
    PluginOptions {
        names: arguments.plugins.clone(),
        project: arguments.project.clone(),
        sync: !arguments.no_sync,
    }
}

fn run_generate(arguments: &GenerateArguments) -> Result<GenerateReport, Failure> {
    let (catalog, templates, uv) = scaffolding()?;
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
    describe: fn(&T) -> String,
) -> ExitCode {
    match result {
        Ok(report) if as_json => match serde_json::to_string_pretty(&report) {
            Ok(text) => {
                println!("{text}");
                ExitCode::SUCCESS
            }
            Err(error) => {
                eprintln!("error: {error}");
                ExitCode::FAILURE
            }
        },
        Ok(report) => {
            print!("{}", describe(&report));
            ExitCode::SUCCESS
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
    text += "\nPlugins (spakky add <name>)\n";
    text += &describe_packages(&catalog.plugins);
    text += "\nCore packages (spakky add <name>)\n";
    text += &describe_packages(&catalog.core);
    text += "\nKinds (spakky generate <kind> <Name>)\n";
    for kind in &catalog.generate {
        text += &format!("  {:<18} {}\n", kind.name, kind.description);
    }
    text
}

fn describe_packages(packages: &[Package]) -> String {
    packages
        .iter()
        .map(|package| {
            format!(
                "  {:<18} {:<14} {}\n",
                package.name, package.category, package.description
            )
        })
        .collect()
}

fn describe_init(report: &InitReport) -> String {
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
    text += "  uv run pytest\n";
    text
}

fn describe_add(report: &AddReport) -> String {
    let mut text = describe_names("Added", &report.added);
    text += &describe_names("Already a dependency", &report.unchanged);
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
