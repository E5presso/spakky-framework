import { spawn } from "child_process";
import {
  AddReport,
  Catalog,
  CatalogPackage,
  CheckReport,
  GenerateReport,
  InfoReport,
  InitReport,
  Launch,
  RemoveReport,
  RoutesReport,
} from "./cliModel";

/**
 * Why a `spakky` command gave no result.
 *
 * `usage` and `failure` are the kinds the command itself prints; `missing` means the
 * executable was not found or could not be started, `crashed` that it ended without the
 * JSON it was asked for, `cancelled` that the caller stopped it.
 */
export type CliErrorKind = "usage" | "failure" | "missing" | "crashed" | "cancelled";

export class CliError extends Error {
  constructor(
    readonly kind: CliErrorKind,
    message: string,
  ) {
    super(message);
    this.name = "CliError";
  }
}

const ERROR_PREFIX = "error: ";

/**
 * Reads what a command run with `--json` wrote.
 *
 * A failed command prints `{"error": {"kind", "message"}}` on stdout, and that message is
 * returned as it is. `spakky check` ends with 1 when it found errors and still prints its
 * report, so the exit code alone does not make a failure.
 */
export function parseOutput<T>(stdout: string, stderr: string, code: number | null): T {
  let parsed: unknown;
  try {
    parsed = JSON.parse(stdout);
  } catch {
    const lines = stderr
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter(Boolean);
    const said = [...lines].reverse().find((line) => line.startsWith(ERROR_PREFIX));
    const message = said?.slice(ERROR_PREFIX.length) ?? lines.at(-1) ?? `spakky exited with code ${code ?? "?"}`;
    throw new CliError(code === 2 ? "usage" : "crashed", message);
  }
  const error = (parsed as { error?: { kind?: unknown; message?: unknown } } | null)?.error;
  if (error && typeof error === "object" && typeof error.message === "string") {
    throw new CliError(error.kind === "usage" ? "usage" : "failure", error.message);
  }
  return parsed as T;
}

/** One run of the executable. Arguments are passed as an array and never through a shell. */
export interface CliRun {
  command: string;
  args: readonly string[];
  cwd?: string;
  /** Receives each line the command writes to stderr, where `uv` reports its progress. */
  onLog?: (line: string) => void;
  /** Ends the command when aborted; the run then rejects with kind `cancelled`. */
  signal?: AbortSignal;
}

/** Starts the executable and returns what it printed as JSON, or rejects with a `CliError`. */
export function runCli<T>(run: CliRun): Promise<T> {
  return new Promise((resolve, reject) => {
    if (run.signal?.aborted) {
      reject(new CliError("cancelled", "cancelled"));
      return;
    }
    // On Unix the command leads its own process group, so cancelling also ends the `uv` it started.
    const grouped = process.platform !== "win32";
    const child = spawn(run.command, [...run.args], { cwd: run.cwd, stdio: ["ignore", "pipe", "pipe"], detached: grouped });
    let stdout = "";
    let stderr = "";
    let pending = "";
    let cancelled = false;
    const cancel = () => {
      cancelled = true;
      if (grouped && child.pid !== undefined) {
        try {
          process.kill(-child.pid);
          return;
        } catch {
          // The group is already gone; the command itself is ended below.
        }
      }
      child.kill();
    };
    run.signal?.addEventListener("abort", cancel, { once: true });
    child.stdout.setEncoding("utf8").on("data", (text: string) => (stdout += text));
    child.stderr.setEncoding("utf8").on("data", (text: string) => {
      stderr += text;
      const lines = (pending + text).split(/\r?\n|\r/);
      pending = lines.pop() ?? "";
      for (const line of lines) {
        run.onLog?.(line);
      }
    });
    child.on("error", (error) => {
      run.signal?.removeEventListener("abort", cancel);
      reject(new CliError("missing", `${run.command}: ${error.message}`));
    });
    child.on("close", (code) => {
      run.signal?.removeEventListener("abort", cancel);
      if (pending) {
        run.onLog?.(pending);
      }
      if (cancelled) {
        reject(new CliError("cancelled", "cancelled"));
        return;
      }
      try {
        resolve(parseOutput<T>(stdout, stderr, code));
      } catch (error) {
        reject(error);
      }
    });
  });
}

/** What a caller may add to a run that takes long. */
export interface Progress {
  onLog?: (line: string) => void;
  signal?: AbortSignal;
}

const CONTENTS_FLAG = "--contents";
/** `source` of a catalog package that was found in the project's environment only. */
const INSTALLED_SOURCE = "installed";

/** What the form of a new project holds; `initArguments` turns it into the command line. */
export interface InitRequest {
  name: string;
  /** Empty: the command derives it from the name. */
  package: string;
  template: string;
  plugins: readonly string[];
  /** Empty: the command's default. */
  python: string;
  docker: boolean;
  /** The folder the project folder is created in. */
  directory: string;
}

/**
 * Arguments of `spakky init` for a request; `dryRun` only asks what would be created, and
 * with `contents` also for the text of every file.
 */
export function initArguments(request: InitRequest, dryRun: boolean, contents = false): string[] {
  const args = ["init", request.name, "--template", request.template, "--dir", request.directory];
  for (const plugin of request.plugins) {
    args.push("--plugin", plugin);
  }
  if (request.package) {
    args.push("--package", request.package);
  }
  if (request.python) {
    args.push("--python", request.python);
  }
  if (request.docker) {
    args.push("--docker");
  }
  if (dryRun) {
    args.push("--dry-run");
    if (contents) {
      args.push(CONTENTS_FLAG);
    }
  }
  args.push("--json");
  return args;
}

export interface GenerateRequest {
  kind: string;
  name: string;
  project: string;
  /** Folder to write into, relative to the project; undefined for the kind's own. */
  path?: string;
}

export function generateArguments(request: GenerateRequest, dryRun: boolean): string[] {
  const args = ["generate", request.kind, request.name, "--project", request.project];
  if (request.path) {
    args.push("--path", request.path);
  }
  if (dryRun) {
    args.push("--dry-run");
  }
  args.push("--json");
  return args;
}

/** How an application is started from the editor. */
export interface RunRequest {
  project: string;
  watch?: boolean;
  /** Value of the setting `spakky.run.envFile`; empty for the command's own choice. */
  envFile?: string;
  /** Value of the setting `spakky.run.port`; only an `asgi` application takes it. */
  port?: number | null;
}

/** Arguments of `spakky run` for a request, without `--print`. */
export function runArguments(request: RunRequest): string[] {
  const args = ["run", "--project", request.project];
  if (request.watch) {
    args.push("--watch");
  }
  if (request.envFile) {
    args.push("--env-file", request.envFile);
  }
  if (request.port) {
    args.push("--port", String(request.port));
  }
  return args;
}

/**
 * The `spakky` commands the views are drawn from.
 *
 * `locate` finds the executable each time, so a virtualenv created after the window
 * opened is used by the next command.
 */
export class Cli {
  private catalogRead: Promise<Catalog> | undefined;
  /** Whether the executable takes `init --dry-run --contents`; assumed until it refuses. */
  private contents = true;

  constructor(
    private readonly locate: () => string | undefined,
    private readonly log: (line: string) => void,
  ) {}

  /** Path of the executable, or undefined when there is none. */
  get command(): string | undefined {
    return this.locate();
  }

  private run<T>(args: readonly string[], progress: Progress = {}, cwd?: string): Promise<T> {
    const command = this.locate();
    if (!command) {
      return Promise.reject(new CliError("missing", "the spakky executable was not found"));
    }
    this.log(`$ spakky ${args.join(" ")}`);
    return runCli<T>({
      command,
      args,
      cwd,
      signal: progress.signal,
      onLog: (line) => {
        this.log(line);
        progress.onLog?.(line);
      },
    });
  }

  /** The catalog is read once per executable; `reset` and a refresh of the views read it again. */
  catalog(): Promise<Catalog> {
    this.catalogRead ??= this.run<Catalog>(["catalog", "--json"]).catch((error) => {
      this.catalogRead = undefined;
      throw error;
    });
    return this.catalogRead;
  }

  /**
   * The plugins installed in a project's environment that no plugin list has: `spakky catalog
   * --project` marks them with the source `installed`.
   */
  async installedPlugins(project: string): Promise<CatalogPackage[]> {
    const catalog = await this.run<Catalog>(["catalog", "--project", project, "--json"]);
    return catalog.plugins.filter((item) => item.source === INSTALLED_SOURCE);
  }

  /** Forgets the catalog, for when another executable is used from now on. */
  reset(): void {
    this.catalogRead = undefined;
    this.contents = true;
  }

  info(project: string): Promise<InfoReport> {
    return this.run(["info", "--project", project, "--json"]);
  }

  routes(root: string): Promise<RoutesReport> {
    return this.run(["routes", root, "--json"]);
  }

  check(root: string, progress?: Progress): Promise<CheckReport> {
    return this.run(["check", root, "--json"], progress);
  }

  launch(request: RunRequest): Promise<Launch> {
    return this.run([...runArguments(request), "--print", "--json"]);
  }

  init(request: InitRequest, dryRun: boolean, progress?: Progress): Promise<InitReport> {
    return this.run(initArguments(request, dryRun), progress);
  }

  /**
   * What `spakky init` would create, with the text of every file. An executable older than
   * `--contents` refuses the flag; it is then asked without, from that run on.
   */
  async plan(request: InitRequest): Promise<InitReport> {
    if (this.contents) {
      try {
        return await this.run(initArguments(request, true, true));
      } catch (error) {
        if (!(error instanceof CliError && error.kind === "usage" && error.message.includes(CONTENTS_FLAG))) {
          throw error;
        }
        this.contents = false;
      }
    }
    return this.run(initArguments(request, true));
  }

  add(project: string, plugins: readonly string[], progress?: Progress): Promise<AddReport> {
    return this.run(["add", ...plugins, "--project", project, "--json"], progress);
  }

  remove(project: string, plugins: readonly string[], progress?: Progress): Promise<RemoveReport> {
    return this.run(["remove", ...plugins, "--project", project, "--json"], progress);
  }

  generate(request: GenerateRequest, dryRun: boolean): Promise<GenerateReport> {
    return this.run(generateArguments(request, dryRun));
  }
}
