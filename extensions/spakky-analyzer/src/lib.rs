//! Static analysis of a Spakky project: its pods, which pod each constructor
//! parameter receives, and which handler receives and emits which event. Source files are parsed, never imported.

pub mod events;
pub mod places;
pub mod pods;
pub mod projects;
pub mod server;
pub mod source;
pub mod symbols;
pub mod text;
