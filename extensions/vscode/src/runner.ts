import * as fs from "fs";
import * as net from "net";
import * as path from "path";
import * as vscode from "vscode";
import { Cli, runArguments, RunRequest } from "./cli";
import { Launch } from "./cliModel";
import { CONFIGURATION_SECTION } from "./locate";
import { Project } from "./projects";
import { AppStatus, baseUrl, debugConfiguration, listenAddress, liveHoverEnv, next, STOPPED } from "./runState";
import { t } from "./text";

const TASK_TYPE = "spakky";
const TASK_SOURCE = "Spakky";
const ENV_FILE_SETTING = "run.envFile";
const PORT_SETTING = "run.port";
const ASGI = "asgi";
const PROBE_MS = 400;
const PROBE_LIMIT_MS = 120_000;
const DEBUGGER_EXTENSION = "ms-python.debugpy";
const PYTHON_EXTENSION = "ms-python.python";
const INSTALL_DEBUGGER = "Install Python Debugger";
const VIRTUALENV = ".venv";
/**
 * Turned on only in what the Dashboard starts (the task, or the debug session) on this
 * computer's own address (see `liveHoverEnv`), so the language server can read the
 * running application for its hovers. They stay off in `spakky run` itself, the `.env`
 * the project is created with and its image, because these endpoints show the inside of
 * the application. A variable of the task wins over the same one in the env file: `uv run`
 * does not override what the environment already has.
 */
export const LIVE_HOVER_ENV: Readonly<Record<string, string>> = {
  SPAKKY_FASTAPI_ACTUATOR_PODS_ENABLED: "true",
  SPAKKY_FASTAPI_ACTUATOR_MAPPINGS_ENABLED: "true",
};

interface Running {
  execution?: vscode.TaskExecution;
  session?: vscode.DebugSession;
  /** The user asked for the end, so its exit code is no failure. */
  stopping: boolean;
  watch: boolean;
  debug: boolean;
  probe?: NodeJS.Timeout;
  ended?: () => void;
}

function connects(host: string, port: number): Promise<boolean> {
  return new Promise((resolve) => {
    const socket = net.connect({ host, port });
    socket.setTimeout(PROBE_MS);
    const finish = (open: boolean) => {
      socket.destroy();
      resolve(open);
    };
    socket.once("connect", () => finish(true));
    socket.once("timeout", () => finish(false));
    socket.once("error", () => finish(false));
  });
}

/** The interpreter of the project's own virtualenv, when it has one. */
function projectPython(directory: string): string | undefined {
  const python =
    process.platform === "win32"
      ? path.join(directory, VIRTUALENV, "Scripts", "python.exe")
      : path.join(directory, VIRTUALENV, "bin", "python");
  return fs.existsSync(python) ? python : undefined;
}

/**
 * Starts the application, the tests and the image build of a project as editor tasks, and
 * follows whether the application runs.
 *
 * A task gets the executable and its arguments as an array; nothing is joined into a shell line.
 */
export class Runner implements vscode.Disposable {
  private readonly changed = new vscode.EventEmitter<void>();
  readonly onDidChange = this.changed.event;
  private readonly statuses = new Map<string, AppStatus>();
  private readonly running = new Map<string, Running>();
  private readonly disposables: vscode.Disposable[] = [this.changed];

  constructor(private readonly cli: Cli) {
    this.disposables.push(
      vscode.tasks.onDidStartTaskProcess((event) => {
        const directory = this.directoryOf(event.execution);
        if (directory) {
          this.apply(directory, { type: "started", listens: this.status(directory).url !== undefined });
        }
      }),
      vscode.tasks.onDidEndTaskProcess((event) => {
        const directory = this.directoryOf(event.execution);
        if (directory) {
          this.ended(directory, event.exitCode);
        }
      }),
      vscode.tasks.onDidEndTask((event) => {
        // A task whose process never started ends without an exit code.
        const directory = this.directoryOf(event.execution);
        if (directory) {
          this.ended(directory, undefined);
        }
      }),
      vscode.debug.onDidStartDebugSession((session) => {
        const directory = session.configuration.spakkyProject as string | undefined;
        const running = directory ? this.running.get(directory) : undefined;
        if (directory && running?.debug) {
          running.session = session;
          this.apply(directory, { type: "started", listens: this.status(directory).url !== undefined });
        }
      }),
      vscode.debug.onDidTerminateDebugSession((session) => {
        const directory = session.configuration.spakkyProject as string | undefined;
        if (directory && this.running.get(directory)?.debug) {
          // The debugger does not tell the exit code; the Debug Console has what happened.
          this.ended(directory, undefined);
        }
      }),
    );
  }

  dispose(): void {
    for (const running of this.running.values()) {
      clearInterval(running.probe);
      running.execution?.terminate();
    }
    for (const disposable of this.disposables) {
      disposable.dispose();
    }
  }

  status(directory: string): AppStatus {
    return this.statuses.get(directory) ?? STOPPED;
  }

  /** Every folder with the status of its application. */
  statusEntries(): [string, AppStatus][] {
    return [...this.statuses.entries()];
  }

  /** The folders whose application is not stopped. */
  active(): string[] {
    return [...this.statuses.entries()].filter(([, status]) => status.state !== "stopped").map(([folder]) => folder);
  }

  private directoryOf(execution: vscode.TaskExecution): string | undefined {
    for (const [directory, running] of this.running) {
      if (running.execution === execution) {
        return directory;
      }
    }
    return undefined;
  }

  private apply(directory: string, event: Parameters<typeof next>[1]): void {
    const before = this.status(directory);
    const after = next(before, event);
    if (after !== before) {
      this.statuses.set(directory, after);
      this.changed.fire();
    }
  }

  private ended(directory: string, code: number | undefined): void {
    const running = this.running.get(directory);
    if (!running) {
      return;
    }
    clearInterval(running.probe);
    this.running.delete(directory);
    this.apply(directory, { type: "exit", code, requested: running.stopping });
    running.ended?.();
  }

  private request(project: Project, watch: boolean): RunRequest {
    const settings = vscode.workspace.getConfiguration(CONFIGURATION_SECTION, vscode.Uri.file(project.directory));
    const port = settings.get<number | null>(PORT_SETTING, null);
    return {
      project: project.directory,
      watch,
      envFile: settings.get<string>(ENV_FILE_SETTING, "") || undefined,
      // Only uvicorn takes a port; the command refuses it for the other kinds.
      port: project.info.run.kind === ASGI ? port : null,
    };
  }

  private task(
    name: string,
    directory: string,
    args: string[],
    dedicated: boolean,
    env?: Readonly<Record<string, string>>,
  ): vscode.Task | undefined {
    const command = this.cli.command;
    if (!command) {
      return undefined;
    }
    const folder = vscode.workspace.getWorkspaceFolder(vscode.Uri.file(directory)) ?? vscode.TaskScope.Workspace;
    const task = new vscode.Task(
      { type: TASK_TYPE, command: args[0], project: directory },
      folder,
      name,
      TASK_SOURCE,
      // `env` is added to the editor's own environment, not put in its place.
      new vscode.ProcessExecution(command, args, env ? { cwd: directory, env: { ...env } } : { cwd: directory }),
      [],
    );
    task.presentationOptions = {
      reveal: vscode.TaskRevealKind.Always,
      panel: dedicated ? vscode.TaskPanelKind.Dedicated : vscode.TaskPanelKind.Shared,
      clear: true,
      focus: false,
      showReuseMessage: false,
    };
    return task;
  }

  /** Watches the port until the application answers on it, or the wait is over. */
  private probe(directory: string, launch: Launch, defaultPort: number | undefined): void {
    const address = listenAddress(launch, defaultPort);
    const running = this.running.get(directory);
    if (!address || !running) {
      return;
    }
    const deadline = Date.now() + PROBE_LIMIT_MS;
    let busy = false;
    running.probe = setInterval(async () => {
      if (busy) {
        return;
      }
      busy = true;
      const open = await connects(address.host, address.port);
      busy = false;
      if (open || Date.now() > deadline) {
        clearInterval(running.probe);
      }
      if (open && this.running.get(directory) === running) {
        this.apply(directory, { type: "listening" });
      }
    }, PROBE_MS);
  }

  private async plan(project: Project, watch: boolean): Promise<{ request: RunRequest; launch: Launch; url?: string }> {
    const request = this.request(project, watch);
    // Asking for the command first shows the command's own message when the project cannot start.
    const launch = await this.cli.launch(request);
    const address = listenAddress(launch, this.defaultPort(launch.run.kind));
    return { request, launch, url: address ? baseUrl(address) : undefined };
  }

  private defaultPort(kind: string): number | undefined {
    return this.catalogPorts.get(kind);
  }

  /** Ports of the run kinds, from the catalog; set by whoever owns the catalog. */
  catalogPorts = new Map<string, number>();

  /** Starts the application in a terminal. Rejects with the command's error when it cannot start. */
  async start(project: Project, watch: boolean): Promise<void> {
    if (this.running.has(project.directory)) {
      return;
    }
    const { request, launch, url } = await this.plan(project, watch);
    const name = watch ? t("{0} (watch)", project.name) : project.name;
    const task = this.task(name, project.directory, runArguments(request), true, liveHoverEnv(launch, LIVE_HOVER_ENV));
    if (!task) {
      return;
    }
    const running: Running = { stopping: false, watch, debug: false };
    this.running.set(project.directory, running);
    this.apply(project.directory, { type: "start", watch, debug: false, url });
    try {
      running.execution = await vscode.tasks.executeTask(task);
    } catch (error) {
      this.ended(project.directory, 1);
      throw error;
    }
    this.probe(project.directory, launch, this.defaultPort(launch.run.kind));
  }

  /** Ends the application and resolves once it is gone. */
  async stop(directory: string): Promise<void> {
    const running = this.running.get(directory);
    if (!running) {
      // Nothing runs: a failed state is cleared.
      this.statuses.delete(directory);
      this.changed.fire();
      return;
    }
    running.stopping = true;
    const gone = new Promise<void>((resolve) => (running.ended = resolve));
    if (running.session) {
      await vscode.debug.stopDebugging(running.session);
    } else if (running.execution) {
      running.execution.terminate();
    } else {
      this.ended(directory, undefined);
    }
    await gone;
  }

  async restart(project: Project): Promise<void> {
    const before = this.running.get(project.directory);
    const watch = before?.watch ?? this.status(project.directory).watch;
    const debug = before?.debug ?? false;
    await this.stop(project.directory);
    if (debug) {
      await this.debug(project);
    } else {
      await this.start(project, watch);
    }
  }

  /**
   * Starts the application under debugpy with what `spakky run --print --json` printed, so
   * the project needs no `launch.json`. Offers the Python Debugger extension when it is missing.
   */
  async debug(project: Project): Promise<void> {
    if (this.running.has(project.directory)) {
      return;
    }
    if (!vscode.extensions.getExtension(DEBUGGER_EXTENSION) && !vscode.extensions.getExtension(PYTHON_EXTENSION)) {
      const choice = await vscode.window.showWarningMessage(
        t("Debugging a Spakky application needs the Python Debugger extension (ms-python.debugpy)."),
        t(INSTALL_DEBUGGER),
      );
      if (choice === t(INSTALL_DEBUGGER)) {
        await vscode.commands.executeCommand("extension.open", DEBUGGER_EXTENSION);
      }
      return;
    }
    const { launch, url } = await this.plan(project, false);
    const running: Running = { stopping: false, watch: false, debug: true };
    this.running.set(project.directory, running);
    this.apply(project.directory, { type: "start", watch: false, debug: true, url });
    const folder = vscode.workspace.getWorkspaceFolder(vscode.Uri.file(project.directory));
    const started = await vscode.debug.startDebugging(
      folder,
      debugConfiguration(launch, projectPython(project.directory), liveHoverEnv(launch, LIVE_HOVER_ENV)),
    );
    if (!started) {
      this.ended(project.directory, 1);
      return;
    }
    this.probe(project.directory, launch, this.defaultPort(launch.run.kind));
  }

  /** Runs `spakky <args>` for a project in a terminal of its own kind (tests, image build). */
  async runTask(name: string, project: Project, args: string[]): Promise<void> {
    const task = this.task(name, project.directory, args, false);
    if (task) {
      await vscode.tasks.executeTask(task);
    }
  }
}
