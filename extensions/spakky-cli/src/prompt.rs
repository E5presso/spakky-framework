//! Questions asked on a terminal when `spakky init` is given too little.

use dialoguer::theme::ColorfulTheme;
use dialoguer::{Input, MultiSelect, Select};

use crate::failure::Failure;

/// Someone to ask.
pub trait Prompt {
    /// Ask for a line of text.
    fn text(&self, question: &str) -> Result<String, Failure>;
    /// Ask to pick one of `choices`; the answer is its index.
    fn one(&self, question: &str, choices: &[String]) -> Result<usize, Failure>;
    /// Ask to pick any of `choices`; the answer is their indexes.
    fn many(&self, question: &str, choices: &[String]) -> Result<Vec<usize>, Failure>;
}

/// Asks on the terminal. The questions are written to stderr.
pub struct Terminal;

impl Terminal {
    fn interrupted(error: dialoguer::Error) -> Failure {
        Failure::failed(format!("the question was not answered: {error}"))
    }
}

impl Prompt for Terminal {
    fn text(&self, question: &str) -> Result<String, Failure> {
        Input::<String>::with_theme(&ColorfulTheme::default())
            .with_prompt(question)
            .interact_text()
            .map_err(Self::interrupted)
    }

    fn one(&self, question: &str, choices: &[String]) -> Result<usize, Failure> {
        Select::with_theme(&ColorfulTheme::default())
            .with_prompt(question)
            .items(choices)
            .default(0)
            .interact()
            .map_err(Self::interrupted)
    }

    fn many(&self, question: &str, choices: &[String]) -> Result<Vec<usize>, Failure> {
        MultiSelect::with_theme(&ColorfulTheme::default())
            .with_prompt(question)
            .items(choices)
            .interact()
            .map_err(Self::interrupted)
    }
}
