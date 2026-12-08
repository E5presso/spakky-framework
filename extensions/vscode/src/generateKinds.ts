import { CatalogKind, InfoProject } from "./cliModel";

/** The layers the kinds of `spakky generate` are listed under, in this order. */
export const KIND_CATEGORIES = ["domain", "application", "interfaces", "infrastructure", "plugin"] as const;

/** English title of each layer; callers hand it to `t`. */
export const CATEGORY_TITLES: Record<string, string> = {
  domain: "Domain",
  application: "Application",
  interfaces: "Interfaces",
  infrastructure: "Infrastructure",
  plugin: "Plugin",
};

export interface KindGroup {
  category: string;
  kinds: CatalogKind[];
}

/** Sorts the kinds into layers; a layer the editor does not know comes after the known ones. */
export function groupKinds(kinds: readonly CatalogKind[]): KindGroup[] {
  const order = [...KIND_CATEGORIES, ...kinds.map((kind) => kind.category)] as string[];
  return [...new Set(order)]
    .map((category) => ({ category, kinds: kinds.filter((kind) => kind.category === category) }))
    .filter((group) => group.kinds.length > 0);
}

const PLUGIN_KIND = "plugin";
const SOURCE_DIRECTORY = "src";

function parts(path: string): string[] {
  return path.split(/[\\/]+/).filter(Boolean);
}

/**
 * The `--path` of `spakky generate` for a folder picked in the explorer, or undefined when
 * the kind's own folder is used instead.
 *
 * A class goes into `src/<package>/` or below it; the `plugin` kind into any folder of the
 * project. `relative` is the folder's path below the project folder, empty for the project
 * folder itself and undefined for a folder outside it.
 */
export function pathArgument(kind: string, relative: string | undefined, packageName: string | null): string | undefined {
  if (relative === undefined) {
    return undefined;
  }
  const folder = parts(relative);
  if (folder.includes("..")) {
    return undefined;
  }
  if (kind === PLUGIN_KIND) {
    return folder.length > 0 ? folder.join("/") : undefined;
  }
  if (!packageName || folder[0] !== SOURCE_DIRECTORY || folder[1] !== packageName) {
    return undefined;
  }
  // The package folder itself would put every kind next to `main.py`; the kind's own folder is meant.
  return folder.length > 2 ? folder.join("/") : undefined;
}

const DISTRIBUTION_PREFIX = "spakky-";

/**
 * The framework packages a kind imports that the project does not have, by the name
 * `spakky add` takes. Other distributions (`pydantic-settings`) are left to the command.
 */
export function missingPlugins(kind: CatalogKind, project: InfoProject): string[] {
  const installed = new Set(project.packages.map((item) => item.name));
  return kind.requires
    .filter((name) => name.startsWith(DISTRIBUTION_PREFIX) && !installed.has(name))
    .map((name) => name.slice(DISTRIBUTION_PREFIX.length));
}

const ADD_HINT = /`spakky add ([a-z0-9-]+)`/;

/** The plugin the message of a failed `spakky generate` says to add first, if it names one. */
export function pluginToAdd(message: string): string | undefined {
  return ADD_HINT.exec(message)?.[1];
}

const PYTHON_EXTENSION = ".py";
const PACKAGE_FILE = "__init__.py";
const TEST_PREFIX = "test_";

/** Of the files `spakky generate` wrote, the one to show: the class, not its package file or its test. */
export function fileToOpen(files: readonly string[]): string | undefined {
  const sources = files.filter((file) => file.endsWith(PYTHON_EXTENSION) && !file.endsWith(PACKAGE_FILE));
  return sources.find((file) => !file.split("/").at(-1)!.startsWith(TEST_PREFIX)) ?? sources[0] ?? files[0];
}
