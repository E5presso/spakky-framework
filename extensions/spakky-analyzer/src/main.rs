//! Command line of the analyzer: prints what it finds as JSON.

use std::path::Path;
use std::process::ExitCode;
use std::time::Instant;

use serde_json::json;
use spakky_analyzer::events::EventFlow;
use spakky_analyzer::pods::PodGraph;
use spakky_analyzer::projects::Projects;
use spakky_analyzer::server;
use spakky_analyzer::source::load;
use spakky_analyzer::symbols::SymbolTable;

const USAGE: &str =
    "usage: spakky-analyzer serve | spakky-analyzer <pods|events> <root> [--timings]";
const SERVE_COMMAND: &str = "serve";
const POD_COMMAND: &str = "pods";
const EVENT_COMMAND: &str = "events";
const TIMINGS_FLAG: &str = "--timings";

fn main() -> ExitCode {
    let arguments: Vec<String> = std::env::args().skip(1).collect();
    let timings = arguments.iter().any(|argument| argument == TIMINGS_FLAG);
    let positional: Vec<&str> = arguments
        .iter()
        .map(String::as_str)
        .filter(|argument| *argument != TIMINGS_FLAG)
        .collect();
    if positional.as_slice() == [SERVE_COMMAND] {
        return match server::run() {
            Ok(()) => ExitCode::SUCCESS,
            Err(error) => {
                eprintln!("{error}");
                ExitCode::FAILURE
            }
        };
    }
    let [command, root] = positional.as_slice() else {
        eprintln!("{USAGE}");
        return ExitCode::from(2);
    };
    if *command != POD_COMMAND && *command != EVENT_COMMAND {
        eprintln!("{USAGE}");
        return ExitCode::from(2);
    }
    let started = Instant::now();
    let modules = match load(Path::new(root), None) {
        Ok(modules) => modules,
        Err(error) => {
            eprintln!("{error}");
            return ExitCode::FAILURE;
        }
    };
    let parsed = started.elapsed();
    let table = SymbolTable::new(&modules);
    let indexed = started.elapsed();
    let output = if *command == POD_COMMAND {
        let graph = PodGraph::analyze_within(&table, &Projects::read(Path::new(root)));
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
