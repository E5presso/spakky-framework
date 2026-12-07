//! An invented "library" project the tests analyze, written to a temporary directory.

// Each test file uses a different part of this module.
#![allow(dead_code)]

use std::fs;
use std::path::PathBuf;
use std::sync::atomic::{AtomicUsize, Ordering};

use spakky_analyzer::events::EventFlow;
use spakky_analyzer::places::Place;
use spakky_analyzer::pods::PodGraph;
use spakky_analyzer::source::load;
use spakky_analyzer::symbols::SymbolTable;

pub const CONTRACTS: &str = include_str!("../library/contracts.py");
pub const LENDING: &str = include_str!("../library/lending.py");
pub const STEREOTYPES: &str = include_str!("../library/stereotypes.py");
pub const PAYMENTS: &str = include_str!("../library/payments.py");
pub const FINES: &str = include_str!("../library/fines.py");
pub const LENDING_FILE: &str = "lending.py";
pub const PAYMENTS_FILE: &str = "payments.py";
pub const FINES_FILE: &str = "fines.py";

static PROJECTS: AtomicUsize = AtomicUsize::new(0);

/// A copy of the library project that is removed when the test ends.
pub struct Project {
    pub root: PathBuf,
}

impl Project {
    /// Write the project, with a file that does not parse inside a hidden directory.
    pub fn write() -> Self {
        let number = PROJECTS.fetch_add(1, Ordering::SeqCst);
        let root = std::env::temp_dir().join(format!(
            "spakky-analyzer-library-{}-{number}",
            std::process::id()
        ));
        let hidden = root.join(".venv").join("lib");
        fs::create_dir_all(&hidden).expect("create the project directories");
        for (name, text) in [
            ("contracts.py", CONTRACTS),
            (LENDING_FILE, LENDING),
            ("stereotypes.py", STEREOTYPES),
            (PAYMENTS_FILE, PAYMENTS),
            (FINES_FILE, FINES),
        ] {
            fs::write(root.join(name), text).expect("write a project file");
        }
        fs::write(hidden.join("broken.py"), "def (:").expect("write the broken file");
        Self {
            root: root.canonicalize().expect("resolve the project directory"),
        }
    }

    pub fn pods(&self) -> PodGraph {
        let modules = load(&self.root, None).expect("load the project");
        PodGraph::analyze(&SymbolTable::new(&modules))
    }

    pub fn flow(&self) -> EventFlow {
        let modules = load(&self.root, None).expect("load the project");
        EventFlow::analyze(&SymbolTable::new(&modules))
    }
}

impl Drop for Project {
    fn drop(&mut self) {
        // A directory that is already gone needs no removal.
        let _ = fs::remove_dir_all(&self.root);
    }
}

/// Return the 1-based line of `lending.py` that contains `text`.
pub fn line_of(text: &str) -> u32 {
    line_in(text, LENDING)
}

/// Return the 1-based line of `source` that contains `text`.
pub fn line_in(text: &str, source: &str) -> u32 {
    let index = source
        .lines()
        .position(|line| line.contains(text))
        .unwrap_or_else(|| panic!("no line contains {text:?}"));
    u32::try_from(index + 1).expect("line number fits")
}

pub fn place(path: &str, line: u32) -> Place {
    Place {
        path: path.to_owned(),
        line,
    }
}
