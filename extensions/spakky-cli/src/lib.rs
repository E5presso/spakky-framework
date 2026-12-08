//! The `spakky` command line: static analysis of a Spakky project (its pods,
//! which pod each constructor parameter receives, and which handler receives
//! and emits which event) and scaffolding (new projects, plugins, generated
//! classes). Source files are parsed, never imported.

pub mod catalog;
pub mod envfile;
pub mod events;
pub mod failure;
pub mod generate;
pub mod init;
pub mod layout;
pub mod manifest;
pub mod naming;
pub mod places;
pub mod plan;
pub mod plugins;
pub mod pods;
pub mod projects;
pub mod prompt;
pub mod server;
pub mod source;
pub mod symbols;
pub mod templates;
pub mod text;
pub mod uv;
