//! The `spakky` command line: static analysis of a Spakky project (its pods,
//! which pod each constructor parameter receives, which handler receives and
//! emits which event, and its entry points), scaffolding (new projects,
//! plugins, generated classes), and running a project (the application, its
//! tests, its container image). Source files are parsed, never imported.

pub mod catalog;
pub mod check;
pub mod container;
pub mod envfile;
pub mod events;
pub mod failure;
pub mod generate;
pub mod image;
pub mod info;
pub mod init;
pub mod installed;
pub mod layout;
pub mod listing;
pub mod live;
pub mod localized;
pub mod manifest;
pub mod naming;
pub mod places;
pub mod plan;
pub mod plugins;
pub mod pods;
pub mod process;
pub mod projects;
pub mod prompt;
pub mod routes;
pub mod run;
pub mod server;
pub mod settings;
pub mod source;
pub mod symbols;
pub mod templates;
pub mod text;
pub mod uv;
pub mod watch;
