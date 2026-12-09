//! `spakky add` and `spakky remove`: the plugins of an existing project.

use std::fs;
use std::path::{Path, PathBuf};

use serde::Serialize;

use crate::catalog::{Catalog, Package};
use crate::envfile::{ENV_EXAMPLE_FILE, EnvFile};
use crate::failure::Failure;
use crate::manifest::Manifest;
use crate::plan::dangling;
use crate::run::absolute;
use crate::uv::Uv;

/// What `spakky add` or `spakky remove` was asked to do.
#[derive(Debug, Clone)]
pub struct PluginOptions {
    /// Plugin or core package names (`fastapi`, `spakky-fastapi`).
    pub names: Vec<String>,
    pub project: PathBuf,
    /// Whether `uv` changes the dependencies; otherwise only `pyproject.toml` is edited.
    pub sync: bool,
}

/// What `spakky add` did.
#[derive(Debug, Serialize)]
pub struct AddReport {
    /// `[project] name`; None when `pyproject.toml` gives no name.
    pub project: Option<String>,
    /// The project directory, from the root of the file system.
    pub directory: String,
    /// Distributions that became dependencies: the plugins, their core
    /// packages, and what the catalog adds with them (a database driver).
    pub added: Vec<String>,
    /// Distributions that were dependencies already.
    pub unchanged: Vec<String>,
    /// Environment variables written to `.env.example`.
    pub env: Vec<String>,
    /// The added distributions that are community plugins: the Spakky project has not verified them.
    pub community: Vec<String>,
    pub synced: bool,
}

/// What `spakky remove` did.
#[derive(Debug, Serialize)]
pub struct RemoveReport {
    /// `[project] name`; None when `pyproject.toml` gives no name.
    pub project: Option<String>,
    /// The project directory, from the root of the file system.
    pub directory: String,
    /// Distributions that are no longer dependencies: the plugins and what the catalog added with them.
    pub removed: Vec<String>,
    /// Named distributions that were not dependencies.
    pub unchanged: Vec<String>,
    /// Core packages the removed plugins came with; they stay, since application code may import them.
    pub kept_core: Vec<String>,
    /// Environment variables taken out of `.env.example`.
    pub env: Vec<String>,
    pub synced: bool,
}

/// Make the named packages, and the core packages they come with, dependencies of the project.
pub fn add(options: &PluginOptions, catalog: &Catalog, uv: &Uv) -> Result<AddReport, Failure> {
    let mut manifest = Manifest::read(&options.project)?;
    let mut packages: Vec<&Package> = Vec::new();
    for name in &options.names {
        let package = catalog.require_package(name)?;
        let with_core = std::iter::once(Ok(package)).chain(
            package
                .core
                .iter()
                .map(|core| catalog.require_package(core)),
        );
        for package in with_core {
            let package = package?;
            if !packages
                .iter()
                .any(|known| known.package == package.package)
            {
                packages.push(package);
            }
        }
    }
    let mut wanted = distributions(&packages);
    for dependency in packages.iter().flat_map(|package| &package.dependencies) {
        if !wanted.contains(dependency) {
            wanted.push(dependency.clone());
        }
    }
    let (unchanged, added): (Vec<String>, Vec<String>) = wanted
        .into_iter()
        .partition(|distribution| manifest.requires(distribution));

    let before = read_environment(&options.project);
    let after = packages.iter().fold(before.clone(), |text, package| {
        EnvFile::with(&text, package)
    });
    let variables = packages
        .iter()
        .filter(|package| EnvFile::with(&before, package) != before)
        .flat_map(|package| package.env.iter().map(|variable| variable.name.clone()))
        .collect();

    if options.sync {
        uv.add(&options.project, &added, false)?;
    } else {
        for distribution in &added {
            manifest.add(distribution)?;
        }
        manifest.save()?;
    }
    if let Err(failure) = write_environment(&options.project, &before, &after) {
        if !options.sync {
            manifest.restore()?;
        }
        return Err(failure);
    }
    Ok(AddReport {
        project: manifest.name(),
        directory: absolute(&options.project)?.display().to_string(),
        community: packages
            .iter()
            .filter(|package| package.is_community() && added.contains(&package.package))
            .map(|package| package.package.clone())
            .collect(),
        added,
        unchanged,
        env: variables,
        synced: options.sync,
    })
}

/// Take the named packages out of the project's dependencies.
pub fn remove(
    options: &PluginOptions,
    catalog: &Catalog,
    uv: &Uv,
) -> Result<RemoveReport, Failure> {
    let mut manifest = Manifest::read(&options.project)?;
    let mut packages: Vec<&Package> = Vec::new();
    for name in &options.names {
        let package = catalog.require_package(name)?;
        if !packages
            .iter()
            .any(|known| known.package == package.package)
        {
            packages.push(package);
        }
    }
    let (removed, unchanged): (Vec<&Package>, Vec<&Package>) = packages
        .iter()
        .partition(|package| manifest.requires(&package.package));
    let mut removed_names = distributions(&removed);
    // What came with a removed package goes with it, unless a package that stays needs it too.
    let staying: Vec<&String> = catalog
        .packages()
        .filter(|package| {
            manifest.requires(&package.package) && !removed_names.contains(&package.package)
        })
        .flat_map(|package| &package.dependencies)
        .collect();
    for dependency in removed.iter().flat_map(|package| &package.dependencies) {
        if manifest.requires(dependency)
            && !staying.contains(&dependency)
            && !removed_names.contains(dependency)
        {
            removed_names.push(dependency.clone());
        }
    }
    let mut kept_core: Vec<String> = removed
        .iter()
        .flat_map(|package| package.core.iter().cloned())
        .filter(|core| !removed_names.contains(core) && manifest.requires(core))
        .collect();
    kept_core.sort();
    kept_core.dedup();

    let before = read_environment(&options.project);
    let after = packages.iter().fold(before.clone(), |text, package| {
        EnvFile::without(&text, &package.package)
    });
    let variables = packages
        .iter()
        .filter(|package| EnvFile::without(&before, &package.package) != before)
        .flat_map(|package| package.env.iter().map(|variable| variable.name.clone()))
        .collect();

    if options.sync {
        uv.remove(&options.project, &removed_names)?;
    } else {
        for distribution in &removed_names {
            manifest.remove(distribution)?;
        }
        manifest.save()?;
    }
    if let Err(failure) = write_environment(&options.project, &before, &after) {
        if !options.sync {
            manifest.restore()?;
        }
        return Err(failure);
    }
    Ok(RemoveReport {
        project: manifest.name(),
        directory: absolute(&options.project)?.display().to_string(),
        removed: removed_names,
        unchanged: distributions(&unchanged),
        kept_core,
        env: variables,
        synced: options.sync,
    })
}

fn distributions(packages: &[&Package]) -> Vec<String> {
    packages
        .iter()
        .map(|package| package.package.clone())
        .collect()
}

/// The project's `.env.example`; a project without one has an empty one.
fn read_environment(project: &Path) -> String {
    fs::read_to_string(project.join(ENV_EXAMPLE_FILE)).unwrap_or_default()
}

fn write_environment(project: &Path, before: &str, after: &str) -> Result<(), Failure> {
    if before == after {
        return Ok(());
    }
    let path = project.join(ENV_EXAMPLE_FILE);
    if dangling(&path) {
        return Err(Failure::failed(format!(
            "{} is a symbolic link to a file that does not exist; nothing is written through it",
            path.display()
        )));
    }
    fs::write(&path, after)
        .map_err(|error| Failure::failed(format!("cannot write {}: {error}", path.display())))
}
