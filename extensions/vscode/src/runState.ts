import { Launch } from "./cliModel";

/** Whether the application of a project runs, as the Dashboard shows it. */
export type AppState = "stopped" | "starting" | "running" | "failed";

export interface AppStatus {
  state: AppState;
  /** Started with `--watch`. */
  watch: boolean;
  /** Started under the debugger. */
  debug: boolean;
  /** Where an `asgi` application listens. */
  url?: string;
  /** Exit code of the run that failed. */
  exitCode?: number;
}

export const STOPPED: AppStatus = { state: "stopped", watch: false, debug: false };

export type AppEvent =
  | { type: "start"; watch: boolean; debug: boolean; url?: string }
  /** The process exists; for a kind without a port there is nothing more to wait for. */
  | { type: "started"; listens: boolean }
  /** The port accepts connections. */
  | { type: "listening" }
  | { type: "exit"; code: number | undefined; requested: boolean };

/** The status after an event. An event that does not fit the state changes nothing. */
export function next(status: AppStatus, event: AppEvent): AppStatus {
  switch (event.type) {
    case "start":
      return { state: "starting", watch: event.watch, debug: event.debug, url: event.url };
    case "started":
      return status.state === "starting" && !event.listens ? { ...status, state: "running" } : status;
    case "listening":
      return status.state === "starting" ? { ...status, state: "running" } : status;
    case "exit":
      if (status.state === "stopped") {
        return status;
      }
      // A run the user stopped ends with the code of its signal, which is no failure.
      return event.requested || event.code === 0 || event.code === undefined
        ? STOPPED
        : { state: "failed", watch: status.watch, debug: status.debug, exitCode: event.code };
  }
}

/** One application the language server reads for the live part of its hovers. */
export interface RunningApp {
  /** `file://` URI of the project folder. */
  folder: string;
  /** Where the application listens, such as `http://127.0.0.1:8000`. */
  url: string;
}

/**
 * What the notification `spakky/runningApps` carries: the applications that run and listen
 * on a port. A starting, failed or stopped application, or one of a kind without a port, is
 * left out, so an empty list tells the server that none runs.
 */
export function runningApps(
  statuses: Iterable<[string, AppStatus]>,
  folderUri: (directory: string) => string,
): { apps: RunningApp[] } {
  const apps: RunningApp[] = [];
  for (const [directory, status] of statuses) {
    if (status.state === "running" && status.url) {
      apps.push({ folder: folderUri(directory), url: status.url });
    }
  }
  return { apps };
}

const HOST_FLAG = "--host";
const PORT_FLAG = "--port";
const DEFAULT_HOST = "127.0.0.1";
/** Addresses that mean "every interface", which a browser cannot open. */
const ANY_HOSTS = ["0.0.0.0", "::", "[::]"];
const ASGI = "asgi";

function valueOf(args: readonly string[], flag: string): string | undefined {
  const at = args.lastIndexOf(flag);
  if (at >= 0 && at + 1 < args.length) {
    return args[at + 1];
  }
  return args.find((argument) => argument.startsWith(`${flag}=`))?.slice(flag.length + 1);
}

/** Host and port an application listens on, or undefined for a kind that opens no port. */
export function listenAddress(launch: Launch, defaultPort: number | undefined): { host: string; port: number } | undefined {
  if (launch.run.kind !== ASGI) {
    return undefined;
  }
  const port = Number(valueOf(launch.module_args, PORT_FLAG) ?? defaultPort);
  if (!Number.isInteger(port) || port <= 0) {
    return undefined;
  }
  const host = valueOf(launch.module_args, HOST_FLAG) ?? DEFAULT_HOST;
  return { host: ANY_HOSTS.includes(host) ? DEFAULT_HOST : host, port };
}

/** Hosts that only this computer reaches. */
const LOOPBACK_HOSTS = ["127.0.0.1", "localhost", "::1", "[::1]"];

/** The variable uvicorn reads its host from when the command line has no `--host`. */
const UVICORN_HOST = "UVICORN_HOST";

/**
 * The variables that turn on what the hovers read, when the application listens on this
 * computer only. An application that listens on every interface (`--host 0.0.0.0`) or on
 * another address would show its pods and routes to the whole network, so it gets none.
 * Without `--host`, uvicorn takes its host from `UVICORN_HOST`, which the project's `.env`
 * or the editor's environment may set to `0.0.0.0`; the variables then come with
 * `UVICORN_HOST` set to this computer's address, which wins over both.
 */
export function liveHoverEnv(
  launch: Launch,
  env: Readonly<Record<string, string>>,
): Readonly<Record<string, string>> | undefined {
  const host = valueOf(launch.module_args, HOST_FLAG);
  if (host === undefined) {
    return launch.run.kind === ASGI ? { ...env, [UVICORN_HOST]: DEFAULT_HOST } : env;
  }
  return LOOPBACK_HOSTS.includes(host) ? env : undefined;
}

export function baseUrl(address: { host: string; port: number }): string {
  const host = address.host.includes(":") && !address.host.startsWith("[") ? `[${address.host}]` : address.host;
  return `http://${host}:${address.port}`;
}

/** What `vscode.debug.startDebugging` takes to start a project under debugpy, without a `launch.json`. */
export interface DebugConfiguration {
  type: "debugpy";
  request: "launch";
  name: string;
  module: string;
  args: string[];
  cwd: string;
  console: "integratedTerminal";
  justMyCode: boolean;
  envFile?: string;
  /** Added to the environment of the debugged process. */
  env?: Record<string, string>;
  python?: string;
  /** Project folder; the Dashboard finds the session of a project by it. */
  spakkyProject: string;
}

/**
 * The debug configuration for what `spakky run --print --json` printed. `python` is the
 * interpreter of the project's virtualenv when it has one; without it the Python
 * extension uses the interpreter selected in the editor.
 */
export function debugConfiguration(
  launch: Launch,
  python?: string,
  env?: Readonly<Record<string, string>>,
): DebugConfiguration {
  const configuration: DebugConfiguration = {
    type: "debugpy",
    request: "launch",
    name: `Spakky: ${launch.project ?? launch.run.target}`,
    module: launch.module,
    args: [...launch.module_args],
    cwd: launch.directory,
    console: "integratedTerminal",
    justMyCode: true,
    spakkyProject: launch.directory,
  };
  if (launch.env_file) {
    configuration.envFile = launch.env_file;
  }
  if (python) {
    configuration.python = python;
  }
  if (env) {
    configuration.env = { ...env };
  }
  return configuration;
}

const SPAKKY_TABLE = /^\s*\[tool\.spakky(\.[^\]]*)?\]/m;

/** Whether the text of a `pyproject.toml` has the table `spakky init` writes, `[tool.spakky]`. */
export function isSpakkyProject(manifest: string): boolean {
  return SPAKKY_TABLE.test(manifest);
}
