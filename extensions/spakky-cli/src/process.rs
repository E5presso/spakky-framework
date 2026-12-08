//! The one place that starts other programs: `uv`, and through it the
//! application and `pytest`, and the container engine.
//!
//! A program either runs to its end while the command waits ([`Invocation::complete`],
//! [`Invocation::capture`]), or it is the command itself ([`Invocation::supervise`]):
//! then it owns the terminal, is told about Ctrl+C, and its exit code becomes
//! the exit code of `spakky`.

use std::ffi::OsString;
use std::io::{self, ErrorKind};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, ExitStatus, Output, Stdio};
use std::sync::mpsc::{self, RecvTimeoutError, Sender};
use std::time::{Duration, Instant};

use crate::failure::{FAILURE_EXIT_CODE, Failure};
use crate::watch::Watcher;

/// How often a supervised program is asked whether it has ended.
const POLL: Duration = Duration::from_millis(50);
/// How long the files have to stay unchanged before the program is started again.
const QUIET: Duration = Duration::from_millis(300);
/// How long a program that was asked to stop is given before it is killed.
const GRACE: Duration = Duration::from_secs(5);
/// Environment variable that sets that time in milliseconds, for an
/// application that needs longer to finish what it is doing.
pub const GRACE_ENVIRONMENT: &str = "SPAKKY_STOP_GRACE_MS";
/// Exit codes of a command that was stopped while no program was running: 128 + the signal.
const INTERRUPTED_EXIT_CODE: u8 = 130;
const TERMINATED_EXIT_CODE: u8 = 143;
const HUNG_UP_EXIT_CODE: u8 = 129;
/// What the exit code of a program that a signal ended is counted from.
#[cfg(unix)]
const SIGNAL_EXIT_BASE: i32 = 128;

/// A program to start, with its arguments and the directory it starts in.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Invocation {
    pub program: OsString,
    pub arguments: Vec<String>,
    pub directory: PathBuf,
}

/// What asks a supervised command to stop.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Stop {
    /// Ctrl+C.
    Interrupt,
    /// A request to end (`SIGTERM`).
    Terminate,
    /// The terminal went away (`SIGHUP`).
    Hangup,
}

impl Stop {
    fn exit_code(self) -> u8 {
        match self {
            Self::Interrupt => INTERRUPTED_EXIT_CODE,
            Self::Terminate => TERMINATED_EXIT_CODE,
            Self::Hangup => HUNG_UP_EXIT_CODE,
        }
    }
}

/// What a supervised command waits for besides the end of its program.
enum Event {
    Stop(Stop),
    Changed(PathBuf),
}

impl Invocation {
    pub fn new(program: impl Into<OsString>, arguments: Vec<String>, directory: &Path) -> Self {
        Self {
            program: program.into(),
            arguments,
            directory: directory.to_path_buf(),
        }
    }

    /// The command line, as it is shown in messages.
    pub fn shown(&self) -> String {
        std::iter::once(self.program.to_string_lossy().into_owned())
            .chain(self.arguments.iter().cloned())
            .collect::<Vec<_>>()
            .join(" ")
    }

    /// Start the program for [`Invocation::supervise`].
    ///
    /// With `grouped`, the program leads a process group of its own (Unix), so
    /// that it can be ended together with every program it started: `uv run`
    /// starts Python, and a worker starts its pool. A terminal then sends
    /// Ctrl+C to this command only, and the program cannot read the terminal;
    /// only a watched program, which is ended and started again, is grouped.
    pub fn spawn(&self, grouped: bool) -> io::Result<Child> {
        let mut command = self.command();
        #[cfg(unix)]
        if grouped {
            use std::os::unix::process::CommandExt;

            command.process_group(0);
        }
        #[cfg(not(unix))]
        let _ = grouped;
        command.spawn()
    }

    fn command(&self) -> Command {
        let mut command = Command::new(&self.program);
        command.args(&self.arguments).current_dir(&self.directory);
        command
    }

    /// Run the program to its end, without a terminal on stdin.
    ///
    /// Its output goes to stderr so that `--json` keeps stdout to itself.
    pub fn complete(&self) -> io::Result<ExitStatus> {
        self.command()
            .stdin(Stdio::null())
            .stdout(Stdio::from(io::stderr()))
            .status()
    }

    /// Run the program to its end and return what it printed.
    pub fn capture(&self) -> io::Result<Output> {
        self.command().stdin(Stdio::null()).output()
    }

    /// Why the program could not be started. `missing` says what to do when it is not installed.
    pub fn start_failure(&self, error: &io::Error, missing: &str) -> Failure {
        if error.kind() == ErrorKind::NotFound {
            Failure::failed(format!(
                "`{}` was not found. {missing}",
                self.program.to_string_lossy()
            ))
        } else {
            Failure::failed(format!("cannot start `{}`: {error}", self.shown()))
        }
    }

    /// Run the program as the command itself and return its exit code.
    ///
    /// The program inherits the terminal. Ctrl+C and a request to end reach it
    /// (see [`forward`]) and the command waits for it to end. With `watch`, a
    /// change of a source file under that directory stops the program and
    /// starts it again, and a program that ends by itself is started again at
    /// the next change; the command then ends only when it is asked to stop.
    /// A watched program runs in a process group of its own (see
    /// [`Invocation::spawn`]), and stopping it ends the whole group.
    pub fn supervise(&self, watch: Option<&Path>, missing: &str) -> Result<u8, Failure> {
        let (sender, receiver) = mpsc::channel::<Event>();
        listen(sender.clone())?;
        let _watcher = match watch {
            Some(root) => Some(Watcher::start(root, move |path| {
                // The command is ending when nobody receives changes any more.
                let _ = sender.send(Event::Changed(path));
            })?),
            None => None,
        };
        let grouped = watch.is_some();
        let grace = grace();
        let start = || {
            self.spawn(grouped)
                .map_err(|error| self.start_failure(&error, missing))
        };
        let mut child = Some(start()?);
        let mut stopping = false;
        let mut restart_at: Option<Instant> = None;
        loop {
            if let Some(running) = child.as_mut()
                && let Some(status) = running.try_wait().map_err(|error| self.lost(&error))?
            {
                let code = exit_code(status);
                if watch.is_none() || stopping {
                    return Ok(code);
                }
                child = None;
                eprintln!(
                    "spakky: `{}` ended with exit code {code}; waiting for changes",
                    self.shown()
                );
            }
            if restart_at.is_some_and(|at| Instant::now() >= at) && !stopping {
                restart_at = None;
                if let Some(mut running) = child.take() {
                    stop(&mut running, grouped, grace).map_err(|error| self.lost(&error))?;
                }
                child = Some(start()?);
            }
            match receiver.recv_timeout(POLL) {
                Ok(Event::Stop(reason)) => match child.as_ref() {
                    Some(running) => {
                        stopping = true;
                        forward(running, reason, grouped);
                    }
                    None => return Ok(reason.exit_code()),
                },
                Ok(Event::Changed(path)) => {
                    if restart_at.is_none() && !stopping {
                        eprintln!("spakky: {} changed; restarting", path.display());
                    }
                    restart_at = Some(Instant::now() + QUIET);
                }
                // Nothing happened, or nobody is left to report: keep waiting for the program.
                Err(RecvTimeoutError::Timeout | RecvTimeoutError::Disconnected) => {}
            }
        }
    }

    fn lost(&self, error: &io::Error) -> Failure {
        Failure::failed(format!("lost track of `{}`: {error}", self.shown()))
    }
}

/// The exit code a program ended with; 128 + the signal when a signal ended it.
fn exit_code(status: ExitStatus) -> u8 {
    if let Some(code) = status.code() {
        // Windows exit codes do not all fit; one that does not is still a failure.
        return u8::try_from(code).unwrap_or(FAILURE_EXIT_CODE);
    }
    signal_exit_code(status)
}

#[cfg(unix)]
fn signal_exit_code(status: ExitStatus) -> u8 {
    use std::os::unix::process::ExitStatusExt;

    status
        .signal()
        .and_then(|signal| u8::try_from(SIGNAL_EXIT_BASE + signal).ok())
        .unwrap_or(FAILURE_EXIT_CODE)
}

#[cfg(not(unix))]
fn signal_exit_code(_status: ExitStatus) -> u8 {
    FAILURE_EXIT_CODE
}

/// Report Ctrl+C, `SIGTERM` and `SIGHUP` to `sender` instead of ending the command.
#[cfg(unix)]
fn listen(sender: Sender<Event>) -> Result<(), Failure> {
    use signal_hook::consts::{SIGHUP, SIGINT, SIGTERM};
    use signal_hook::iterator::Signals;

    let mut signals = Signals::new([SIGINT, SIGTERM, SIGHUP])
        .map_err(|error| Failure::failed(format!("cannot listen for signals: {error}")))?;
    std::thread::spawn(move || {
        for signal in signals.forever() {
            let reason = match signal {
                SIGINT => Stop::Interrupt,
                SIGHUP => Stop::Hangup,
                _ => Stop::Terminate,
            };
            if sender.send(Event::Stop(reason)).is_err() {
                return;
            }
        }
    });
    Ok(())
}

/// Report Ctrl+C, Ctrl+Break and the closing of the console to `sender` instead of ending the command.
#[cfg(windows)]
fn listen(sender: Sender<Event>) -> Result<(), Failure> {
    ctrlc::set_handler(move || {
        // The command is ending when nobody receives the event any more.
        let _ = sender.send(Event::Stop(Stop::Interrupt));
    })
    .map_err(|error| Failure::failed(format!("cannot listen for Ctrl+C: {error}")))
}

#[cfg(not(any(unix, windows)))]
fn listen(_sender: Sender<Event>) -> Result<(), Failure> {
    Ok(())
}

/// How long a program is given to stop: [`GRACE`], or what [`GRACE_ENVIRONMENT`] says.
fn grace() -> Duration {
    std::env::var(GRACE_ENVIRONMENT)
        .ok()
        .and_then(|value| value.trim().parse::<u64>().ok())
        .map_or(GRACE, Duration::from_millis)
}

/// Pass a request to stop on to the program.
///
/// A terminal sends Ctrl+C to every process in the foreground, the program
/// included; sending it again would be a second Ctrl+C, which many programs
/// take as "stop at once". So without a group of its own, `SIGINT` is passed
/// on only when stdin is not a terminal, which is how `uv run` decides too.
///
/// A `grouped` program is not in the foreground of the terminal and gets
/// nothing from it, so Ctrl+C is always passed on. Who gets it depends on
/// stdin: `uv run` does not pass `SIGINT` on to an application in its own
/// process group while stdin is a terminal, because it takes the terminal to
/// have delivered it already. In that case the signal goes to the whole
/// group, and the application gets it once. Otherwise it goes to `uv` alone,
/// which passes it on; sending it to the group as well would be a second
/// Ctrl+C, which makes a server or a worker drop what it is doing.
///
/// `SIGTERM` and `SIGHUP` reach this process alone and `uv run` always
/// passes them on, so they go to `uv` alone.
#[cfg(unix)]
fn forward(child: &Child, reason: Stop, grouped: bool) {
    use std::io::IsTerminal;

    use nix::sys::signal::Signal;

    let interactive = io::stdin().is_terminal();
    let (signal, whole_group) = match reason {
        Stop::Interrupt if !grouped && interactive => return,
        Stop::Interrupt => (Signal::SIGINT, grouped && interactive),
        Stop::Terminate => (Signal::SIGTERM, false),
        Stop::Hangup => (Signal::SIGHUP, false),
    };
    send(child, signal, whole_group);
}

/// The console has already delivered Ctrl+C to the program; there is nothing to pass on.
#[cfg(not(unix))]
fn forward(_child: &Child, _reason: Stop, _grouped: bool) {}

/// Signal the program, or with `grouped` the process group it leads.
#[cfg(unix)]
fn send(child: &Child, signal: nix::sys::signal::Signal, grouped: bool) {
    use nix::sys::signal::{kill, killpg};
    use nix::unistd::Pid;

    if let Ok(id) = i32::try_from(child.id()) {
        // A program that has just ended cannot be signalled, and need not be.
        let _ = if grouped {
            killpg(Pid::from_raw(id), signal)
        } else {
            kill(Pid::from_raw(id), signal)
        };
    }
}

/// End the program before it is started again: ask first, kill after `grace`.
///
/// The request goes to the program, which passes it on as [`forward`] says.
/// With `grouped`, the kill goes to the whole process group: killing `uv`
/// alone would leave the application it started running, next to the one
/// that is started in its place. The group is killed even when its leader
/// ended in time, so that nothing the leader started stays behind.
#[cfg(unix)]
pub fn stop(child: &mut Child, grouped: bool, grace: Duration) -> io::Result<()> {
    use nix::sys::signal::Signal;

    send(child, Signal::SIGTERM, false);
    let deadline = Instant::now() + grace;
    let mut ended = false;
    while !ended && Instant::now() < deadline {
        ended = child.try_wait()?.is_some();
        if !ended {
            std::thread::sleep(POLL);
        }
    }
    if grouped {
        send(child, Signal::SIGKILL, true);
    }
    if !ended {
        // A leader that the group kill has ended already is fine.
        let _ = child.kill();
        child.wait()?;
    }
    Ok(())
}

/// End the program and the programs it started before it is started again.
///
/// `uv run` starts Python as a process of its own, which ending `uv` alone would leave running.
#[cfg(windows)]
pub fn stop(child: &mut Child, _grouped: bool, _grace: Duration) -> io::Result<()> {
    const TASKKILL: &str = "taskkill";

    let ended = Command::new(TASKKILL)
        .args(["/PID", &child.id().to_string(), "/T", "/F"])
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status();
    if !ended.is_ok_and(|status| status.success()) {
        // Without `taskkill` only the program itself can be ended; one that has ended already is fine.
        let _ = child.kill();
    }
    child.wait().map(|_| ())
}

#[cfg(not(any(unix, windows)))]
pub fn stop(child: &mut Child, _grouped: bool, _grace: Duration) -> io::Result<()> {
    child.kill()?;
    child.wait().map(|_| ())
}
