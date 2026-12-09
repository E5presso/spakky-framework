/** Shapes of what the `spakky` commands print with `--json`; `extensions/spakky-cli/README.md` documents them. */

export interface RunTarget {
  /** `asgi`, `celery` or `module`. */
  kind: string;
  target: string;
}

export interface CatalogTemplate {
  name: string;
  description: string;
  /** What the template makes, in a few words. Absent before spakky-cli 0.4.0's catalog had it. */
  title?: string;
  /** The code the project starts with, as one sentence. */
  example?: string;
  /** Codicon name. */
  icon: string;
  plugins: string[];
  run: RunTarget;
}

export interface CatalogPackage {
  /** Short name (`fastapi`). */
  name: string;
  /** Distribution name (`spakky-fastapi`). */
  package: string;
  description: string;
  category: string;
  core: string[];
  dependencies: string[];
  /** The server an application with this package connects to when it starts. */
  needs_service?: string;
  env: { name: string; example: string; required: boolean; set: boolean }[];
}

export interface CatalogKind {
  name: string;
  aliases: string[];
  description: string;
  /** `domain`, `application`, `interfaces`, `infrastructure` or `plugin`. */
  category: string;
  /** Codicon name. */
  icon: string;
  directory: string;
  suffix: string;
  /** Distributions the generated code imports. */
  requires: string[];
}

export interface CatalogRunKind {
  kind: string;
  description: string;
  /** How a project of this kind runs, in a few words (`Served by uvicorn`). */
  summary?: string;
  command: string[];
  /** The port an `asgi` application listens on unless told otherwise. */
  port?: number;
}

/** `spakky catalog --json`. */
export interface Catalog {
  templates: CatalogTemplate[];
  core: CatalogPackage[];
  plugins: CatalogPackage[];
  generate: CatalogKind[];
  run: CatalogRunKind[];
}

/** `spakky init --json`, with or without `--dry-run`. */
export interface InitReport {
  project: string;
  package: string;
  template: string;
  plugins: string[];
  core: string[];
  python: string;
  directory: string;
  run: RunTarget;
  synced: boolean;
  files: string[];
  dry_run: boolean;
  dependencies: string[];
  dev_dependencies: string[];
  /** The text of every file of `files`; only from `--dry-run --contents`. */
  contents?: { path: string; content: string }[];
}

/** `spakky add --json`. */
export interface AddReport {
  project: string | null;
  directory: string;
  added: string[];
  unchanged: string[];
  env: string[];
  synced: boolean;
}

/** `spakky remove --json`. */
export interface RemoveReport {
  project: string | null;
  directory: string;
  removed: string[];
  unchanged: string[];
  /** Core packages that came with the removed plugins and stay. */
  kept_core: string[];
  env: string[];
  synced: boolean;
}

/** `spakky generate --json`. */
export interface GenerateReport {
  kind: string;
  name: string;
  project: string | null;
  directory: string;
  files: string[];
  dry_run: boolean;
  formatted: boolean;
}

export interface InfoPackage {
  name: string;
  /** Version pinned by `uv.lock`; null without a lock file. */
  version: string | null;
  /** What `pyproject.toml` asks for; null for a package that came with another. */
  requirement: string | null;
  /** `framework`, `core`, `plugin`, `tool` or `other`. */
  role: string;
  short_name: string | null;
  category: string | null;
}

export interface InfoProject {
  name: string | null;
  version: string | null;
  directory: string;
  package: string | null;
  /** Both are null when `pyproject.toml` has no `[tool.spakky.run]`. */
  run: { kind: string | null; target: string | null };
  python: { pinned: string | null; requires: string | null };
  /** `uv.lock` or `pyproject.toml`. */
  packages_from: string;
  packages: InfoPackage[];
  plugins: string[];
}

/** `spakky info --json`. */
export interface InfoReport {
  cli: { version: string };
  uv: { program: string; version: string | null };
  project: InfoProject | null;
}

export interface Route {
  /** `http`, `websocket`, `grpc`, `cli`, `event`, `task` or `schedule`. */
  kind: string;
  method: string | null;
  path: string | null;
  /** False when the path is not a string literal and reads `<dynamic>`. */
  resolved: boolean;
  detail: string | null;
  controller: string | null;
  handler: string | null;
  /** Relative to the analyzed root; null for a route a plugin registers. */
  file: string | null;
  line: number | null;
  provided_by: string | null;
}

/** `spakky routes --json`. */
export interface RoutesReport {
  root: string;
  routes: Route[];
}

export interface CheckDiagnostic {
  path: string;
  line: number;
  column: number;
  /** `error`, `warning` or `information`. */
  severity: string;
  source: string;
  /** The rule that found it (`missing-pod`); a command older than the codes leaves it out. */
  code?: string;
  /** The names `message` is worded with (`type`, `event`, `chain`). */
  arguments?: Record<string, unknown>;
  /** The finding in the command's own English words. */
  message: string;
  related: { path: string; line: number; message: string }[];
}

/** `spakky check --json`. */
export interface CheckReport {
  root: string;
  diagnostics: CheckDiagnostic[];
  summary: { files: number; errors: number; warnings: number; information: number };
}

/** `spakky run --print --json`. */
export interface Launch {
  program: string;
  args: string[];
  env_file: string | null;
  project: string | null;
  directory: string;
  run: RunTarget;
  /** The Python module a debugger starts, and its arguments. */
  module: string;
  module_args: string[];
}

/** What `[tool.spakky.run]` starts, or `undefined` when the table or one of its keys is missing. */
export function configuredRun(project: InfoProject): RunTarget | undefined {
  const { kind, target } = project.run;
  return kind && target ? { kind, target } : undefined;
}
