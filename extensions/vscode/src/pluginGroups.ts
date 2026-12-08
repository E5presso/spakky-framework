import { Catalog, CatalogPackage, InfoProject } from "./cliModel";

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
 */
export function pluginSections(catalog: Catalog, project: InfoProject): PluginSections {
  const packages = new Map(project.packages.map((item) => [item.name, item]));
  const rows = [...catalog.plugins, ...catalog.core].map((item): PluginRow => {
    const found = packages.get(item.package);
    return {
      package: item,
      version: found ? (found.version ?? found.requirement) : null,
      installed: found !== undefined,
      transitive: found !== undefined && found.requirement === null,
    };
  });
  const installed = rows.filter((row) => row.installed);
  const available = rows.filter((row) => !row.installed);
  return {
    installed,
    available: byCategory(available),
    installedCount: installed.length,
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

/** How the editor shows each category of the catalog; one it does not know keeps its own name. */
const CATEGORIES: Record<string, { title: string; icon: string }> = {
  web: { title: "Web", icon: "globe" },
  cli: { title: "CLI", icon: "terminal" },
  data: { title: "Data", icon: "database" },
  messaging: { title: "Messaging", icon: "mail" },
  security: { title: "Security", icon: "shield" },
  observability: { title: "Observability", icon: "pulse" },
  agent: { title: "AI Agents", icon: "hubot" },
  core: { title: "Core", icon: "package" },
};

export const CATEGORY_NAMES: readonly string[] = Object.values(CATEGORIES).map((category) => category.title);

/** English title of a plugin category; callers hand it to `t`. */
export function categoryTitle(category: string): string {
  return CATEGORIES[category]?.title ?? category;
}

export function categoryIcon(category: string): string {
  return CATEGORIES[category]?.icon ?? "extensions";
}
