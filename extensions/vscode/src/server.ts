import * as path from "path";

export const SERVER_EXECUTABLE = "spakky-analyzer";
export const INSTALL_COMMAND = "uv add --dev spakky-analyzer";

const WINDOWS = "win32";
const WINDOWS_SUFFIX = ".exe";
const VIRTUALENV_DIRECTORY = ".venv";
const BUNDLED_DIRECTORY = "bin";

/** Everything the search for the server reads from its surroundings. */
export interface ServerSearch {
  /** Value of the environment variable SPAKKY_LANGUAGE_SERVER. */
  override: string | undefined;
  /** Value of the setting spakky.languageServer.command. */
  configured: string | undefined;
  /** Paths of the workspace folders, in the order the editor lists them. */
  workspaceFolders: readonly string[];
  /** Folder the extension is installed in. */
  extensionPath: string;
  /** `process.platform` of the machine the server runs on. */
  platform: string;
  /** Value of the environment variable PATH. */
  searchPath: string | undefined;
  /** Whether a file exists at this path. */
  exists: (file: string) => boolean;
}

export type ServerSource = "environment" | "setting" | "virtualenv" | "bundled" | "path";

export interface ServerLocation {
  command: string;
  source: ServerSource;
}

/**
 * Finds the spakky-analyzer executable.
 *
 * Order: SPAKKY_LANGUAGE_SERVER, the setting spakky.languageServer.command, the
 * virtualenv of a workspace folder, the one packaged with the extension, PATH.
 * The first two are returned as written, without checking that they exist.
 * Returns undefined when none of them has the executable.
 */
export function findServer(search: ServerSearch): ServerLocation | undefined {
  if (search.override) {
    return { command: search.override, source: "environment" };
  }
  if (search.configured) {
    return { command: search.configured, source: "setting" };
  }
  const windows = search.platform === WINDOWS;
  const paths = windows ? path.win32 : path.posix;
  const executable = windows ? SERVER_EXECUTABLE + WINDOWS_SUFFIX : SERVER_EXECUTABLE;
  const scripts = windows ? "Scripts" : "bin";
  for (const folder of search.workspaceFolders) {
    const installed = paths.join(folder, VIRTUALENV_DIRECTORY, scripts, executable);
    if (search.exists(installed)) {
      return { command: installed, source: "virtualenv" };
    }
  }
  const bundled = paths.join(search.extensionPath, BUNDLED_DIRECTORY, executable);
  if (search.exists(bundled)) {
    return { command: bundled, source: "bundled" };
  }
  for (const directory of (search.searchPath ?? "").split(paths.delimiter)) {
    if (!directory) {
      continue;
    }
    const onPath = paths.join(directory, executable);
    if (search.exists(onPath)) {
      return { command: onPath, source: "path" };
    }
  }
  return undefined;
}

/** The one message shown when `findServer` finds nothing. */
export const SERVER_NOT_FOUND_MESSAGE =
  `Spakky: the ${SERVER_EXECUTABLE} executable was not found. ` +
  `Run "${INSTALL_COMMAND}" in this project, then run "Spakky: Restart Server".`;
