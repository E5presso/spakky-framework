import { Catalog, CatalogPackage, InfoProject } from "./cliModel";
import { localized } from "./text";

/** One package of the Plugins view. */
export interface PluginRow {
  package: CatalogPackage;
  /** Version pinned by `uv.lock`, or what `pyproject.toml` asks for. */
  version: string | null;
  installed: boolean;
  /** Installed because another package needs it, not because `pyproject.toml` names it. */
  transitive: boolean;
}

export interface PluginCategory {
  category: string;
  rows: PluginRow[];
}

export interface PluginSections {
  /** What the project has, in one list: its plugins first, the core packages after them. */
  installed: PluginRow[];
  /** What it can add, by category. */
  available: PluginCategory[];
  installedCount: number;
  availableCount: number;
}

function byCategory(rows: PluginRow[]): PluginCategory[] {
  const categories: PluginCategory[] = [];
  for (const row of rows) {
    let category = categories.find((candidate) => candidate.category === row.package.category);
    if (!category) {
      category = { category: row.package.category, rows: [] };
      categories.push(category);
    }
    category.rows.push(row);
  }
  return categories;
}

/**
 * Sorts the packages of the catalog into what the project has and what it can add, in the
 * order of the catalog: the plugins first, the core packages last. What it can add is by category.
 *
 * `installed` are the plugins found in the project's environment that no list knows; they are
 * part of what the project has.
 */
export function pluginSections(catalog: Catalog, project: InfoProject, installed: readonly CatalogPackage[] = []): PluginSections {
  const packages = new Map(project.packages.map((item) => [item.name, item]));
  const listed = new Set([...catalog.plugins, ...catalog.core].map((item) => item.package));
  const unlisted = installed.filter((item) => !listed.has(item.package));
  const rows = [...catalog.plugins, ...unlisted, ...catalog.core].map((item): PluginRow => {
    const found = packages.get(item.package);
    const present = found !== undefined || unlisted.includes(item);
    return {
      package: item,
      version: found ? (found.version ?? found.requirement ?? item.version ?? null) : present ? (item.version ?? null) : null,
      installed: present,
      transitive: found !== undefined && found.requirement === null,
    };
  });
  const has = rows.filter((row) => row.installed);
  const available = rows.filter((row) => !row.installed);
  return {
    installed: has,
    available: byCategory(available),
    installedCount: has.length,
    availableCount: available.length,
  };
}

/** A warning about the versions `spakky info` found; `values` fill the placeholders of `text`. */
export interface VersionWarning {
  text: string;
  values: string[];
}

const FRAMEWORK_ROLES = ["framework", "core", "plugin"];
const TOOL_PACKAGE = "spakky-cli";
const LOCK_FILE = "uv.lock";

/**
 * Finds versions that do not go together: the running command line against the one the
 * project pins, and framework packages that are not all on one version. Only a lock
 * file names exact versions, so a project without one gets no warning.
 */
export function versionWarnings(cliVersion: string, project: InfoProject): VersionWarning[] {
  if (project.packages_from !== LOCK_FILE) {
    return [];
  }
  const warnings: VersionWarning[] = [];
  const pinned = project.packages.find((item) => item.name === TOOL_PACKAGE)?.version;
  if (pinned && pinned !== cliVersion) {
    warnings.push({
      text: "The editor runs spakky {0}, and the project pins spakky-cli {1}.",
      values: [cliVersion, pinned],
    });
  }
  const framework = project.packages.filter((item) => FRAMEWORK_ROLES.includes(item.role) && item.version);
  const versions = [...new Set(framework.map((item) => item.version!))];
  if (versions.length > 1) {
    const main = project.packages.find((item) => item.role === "framework")?.version ?? versions[0];
    const others = framework.filter((item) => item.version !== main).map((item) => `${item.name} ${item.version}`);
    warnings.push({
      text: "Spakky packages are on different versions: spakky {0}, but {1}.",
      values: [main, others.join(", ")],
    });
  }
  return warnings;
}

/** The version of the framework a project is on, for its summary line. */
export function frameworkVersion(project: InfoProject): string | null {
  const framework = project.packages.find((item) => item.role === "framework");
  return framework ? (framework.version ?? framework.requirement) : null;
}

const UNKNOWN_CATEGORY_ICON = "extensions";
const COMMUNITY = "community";

/**
 * How a plugin category is shown: the title and icon `spakky catalog` gives it. A category
 * the catalog does not list (a plugin installed in the project may name its own) keeps its name.
 */
export function categoryOf(catalog: Catalog, name: string): { title: string; icon: string } {
  const category = catalog.categories?.find((candidate) => candidate.name === name);
  return category ? { title: localized(category.title), icon: category.icon } : { title: name, icon: UNKNOWN_CATEGORY_ICON };
}

/** Whether a package was published outside the Spakky repository, which the project does not verify. */
export function isCommunity(item: CatalogPackage): boolean {
  return item.publisher === COMMUNITY;
}

/** Which plugin list the catalog was read from, as words for `t` with their values. */
export function listSource(catalog: Catalog): { text: string; values: string[] }[] {
  const list = catalog.list;
  if (!list) {
    return [];
  }
  const lines: { text: string; values: string[] }[] = [];
  if (list.source === "online") {
    lines.push({ text: "The plugin list was downloaded from {0}.", values: [list.url ?? ""] });
  } else if (list.source === "cache") {
    lines.push({ text: "The plugin list is the copy downloaded earlier from {0}.", values: [list.url ?? ""] });
  } else {
    lines.push({ text: "The plugin list is the one built into spakky.", values: [] });
  }
  if (list.problem) {
    lines.push({ text: "It could not be downloaded: {0}", values: [list.problem] });
  }
  return lines;
}

/** English words of `listSource`; `t` receives them through the Plugins view. */
export const LIST_SOURCE_TEXTS = [
  "The plugin list was downloaded from {0}.",
  "The plugin list is the copy downloaded earlier from {0}.",
  "The plugin list is the one built into spakky.",
  "It could not be downloaded: {0}",
];
