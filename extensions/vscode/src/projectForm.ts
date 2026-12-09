import { Catalog, CatalogPackage, InitReport } from "./cliModel";
import { NameProblem, nameProblem } from "./names";
import { categoryOf, isCommunity } from "./pluginGroups";
import { localized } from "./text";

/** One plugin of the new-project form. */
export interface PluginChoice {
  name: string;
  description: string;
  /** Distribution name on PyPI (`spakky-redis`). */
  package: string;
  /** Core packages that come with it. */
  core: string[];
  /** The server an application with it needs running, if any. */
  needsService?: string;
  /** Published outside the Spakky repository; the project has not verified it. */
  community: boolean;
}

/** The plugins of one category, in the order of the catalog. */
export interface PluginGroup {
  category: string;
  /** The name of the category in the display language, as the catalog has it. */
  title: string;
  /** Which colour of the page's palette marks the category: its place among the categories. */
  tone: number;
  plugins: PluginChoice[];
}

export interface TemplateChoice {
  name: string;
  /** What the template makes, in a few words (`HTTP API with FastAPI`). */
  title: string;
  /** The code the project starts with, as one sentence; empty when the catalog has none. */
  example: string;
  icon: string;
  /** Plugins the template brings; the form shows them selected and locked. */
  plugins: string[];
  /** `asgi`, `celery` or `module`. */
  runKind: string;
  /** How a project of that kind runs, in the words of the catalog (`Served by uvicorn`). */
  runSummary: string;
  /** The stereotypes the example code is made of, outermost first (`ApiController`, `UseCase`). */
  steps: string[];
  /** Those of `steps` an event reaches instead of a call (`EventHandler`). */
  eventDriven: string[];
  /** The tone of the category of the template's first plugin; undefined for a template without one. */
  tone?: number;
}

/** What the new-project page draws its choices from. */
export interface FormModel {
  templates: TemplateChoice[];
  groups: PluginGroup[];
}

/** Sorts the catalog into the choices of the form: templates as cards, plugins by category. */
export function formModel(catalog: Catalog): FormModel {
  const groups: PluginGroup[] = [];
  for (const plugin of catalog.plugins) {
    let group = groups.find((candidate) => candidate.category === plugin.category);
    if (!group) {
      group = { category: plugin.category, title: categoryOf(catalog, plugin.category).title, tone: groups.length, plugins: [] };
      groups.push(group);
    }
    group.plugins.push(choice(plugin));
  }
  const templates = catalog.templates.map((template) => {
    const kind = catalog.run.find((candidate) => candidate.kind === template.run.kind);
    const first = catalog.plugins.find((plugin) => plugin.name === template.plugins[0]);
    // A catalog older than these words still has a description of the template and of the run kind.
    return {
      // The English sentence is read; every language names the same decorators.
      steps: stereotypesOf((template.example ?? template.description).en),
      eventDriven: template.event_driven ?? [],
      tone: groups.find((group) => group.category === first?.category)?.tone,
      name: template.name,
      title: localized(template.title ?? template.description),
      example: template.example ? localized(template.example) : "",
      icon: template.icon,
      plugins: template.plugins,
      runKind: template.run.kind,
      runSummary: kind ? localized(kind.summary ?? kind.description) : template.run.kind,
    };
  });
  return { templates, groups };
}

/** The decorators a sentence of the catalog names (`One @ApiController and one @UseCase.`), each once, in order. */
export function stereotypesOf(sentence: string): string[] {
  return [...new Set([...sentence.matchAll(/@([A-Za-z_]\w*)/g)].map((match) => match[1]))];
}

function choice(plugin: CatalogPackage): PluginChoice {
  return {
    name: plugin.name,
    description: localized(plugin.description),
    package: plugin.package,
    core: plugin.core,
    needsService: plugin.needs_service,
    community: isCommunity(plugin),
  };
}

/** One row of the preview of the files a project will hold. */
export interface FileRow {
  name: string;
  /** From the project folder (`src/shop/main.py`). */
  path: string;
  /** How many folders deep the row is. */
  depth: number;
  folder: boolean;
}

interface Folder {
  folders: Map<string, Folder>;
  files: string[];
}

/** The file that only marks a folder as a Python package. */
export const PACKAGE_MARKER = "__init__.py";

/** The paths of `files` without the package markers, and how many markers there were. */
export function withoutMarkers(files: readonly string[]): { files: string[]; markers: number } {
  const kept = files.filter((file) => file.split("/").pop() !== PACKAGE_MARKER);
  return { files: kept, markers: files.length - kept.length };
}

/**
 * Turns the paths of `spakky init --dry-run` into the rows of a file tree: folders before
 * files, each by name, and a folder that only holds one folder joined with it (`src/shop`).
 * A path that ends with `/` is a folder without a file to show.
 */
export function fileRows(files: readonly string[]): FileRow[] {
  const root: Folder = { folders: new Map(), files: [] };
  for (const file of files) {
    const parts = file.split("/");
    let folder = root;
    for (const part of parts.slice(0, -1)) {
      let next = folder.folders.get(part);
      if (!next) {
        next = { folders: new Map(), files: [] };
        folder.folders.set(part, next);
      }
      folder = next;
    }
    const name = parts[parts.length - 1];
    if (name) {
      folder.files.push(name);
    }
  }
  const rows: FileRow[] = [];
  const walk = (folder: Folder, depth: number, above: string): void => {
    for (const name of [...folder.folders.keys()].sort()) {
      let label = name;
      let inner = folder.folders.get(name)!;
      while (inner.files.length === 0 && inner.folders.size === 1) {
        const [only] = inner.folders.keys();
        label += `/${only}`;
        inner = inner.folders.get(only)!;
      }
      rows.push({ name: label, path: above + label, depth, folder: true });
      walk(inner, depth + 1, `${above}${label}/`);
    }
    for (const name of [...folder.files].sort()) {
      rows.push({ name, path: above + name, depth, folder: false });
    }
  };
  walk(root, 0, "");
  return rows;
}

/** What the preview of the form shows about a project that would be created. */
export interface Preview {
  project: string;
  package: string;
  directory: string;
  python: string;
  run: string;
  /** The tree without the package markers, which would be half of its rows. */
  files: FileRow[];
  fileCount: number;
  /** How many `__init__.py` files the tree leaves out. */
  markerCount: number;
  dependencies: Dependency[];
  devDependencies: Dependency[];
  template: string;
  /** How many plugins the project has, the template's own included. */
  pluginCount: number;
  /** The text of each file by its path; empty when the command does not say. */
  contents: Record<string, string>;
  /** The file the page opens first: where the application starts, if its text is known. */
  entry?: string;
}

/** One distribution the project depends on. */
export interface Dependency {
  name: string;
  /** The tone of its plugin's category; undefined for anything that is not a plugin. */
  tone?: number;
}

/** The file that lists the dependencies; the preview shows it on a tab of its own. */
export const MANIFEST_FILE = "pyproject.toml";
const SOURCE_FOLDER = "src";
const MODULE_SUFFIX = ".py";

/** The file of the module `[tool.spakky.run] target` names (`shop.main:api` is `src/shop/main.py`). */
function entryFile(target: string): string {
  return `${SOURCE_FOLDER}/${target.split(":")[0].split(".").join("/")}${MODULE_SUFFIX}`;
}

/**
 * What the page shows of a plan. `catalog` says which category a dependency belongs to;
 * without it no dependency has a tone.
 */
export function preview(plan: InitReport, catalog?: Catalog): Preview {
  const tones = new Map((catalog ? formModel(catalog).groups : []).flatMap((group) => group.plugins.map((plugin) => [plugin.package, group.tone])));
  const dependency = (name: string): Dependency => {
    const tone = tones.get(name);
    return tone === undefined ? { name } : { name, tone };
  };
  const contents = Object.fromEntries((plan.contents ?? []).map((file) => [file.path, file.content]));
  const entry = entryFile(plan.run.target);
  const shown = withoutMarkers(plan.files);
  // A folder that held nothing but its marker is still a folder of the project.
  const folders = plan.files
    .filter((file) => !shown.files.includes(file))
    .map((file) => file.slice(0, file.length - PACKAGE_MARKER.length));
  return {
    project: plan.project,
    package: plan.package,
    directory: plan.directory,
    python: plan.python,
    run: `${plan.run.kind} · ${plan.run.target}`,
    files: fileRows([...shown.files, ...folders]),
    fileCount: plan.files.length,
    markerCount: shown.markers,
    dependencies: plan.dependencies.map(dependency),
    devDependencies: plan.dev_dependencies.map(dependency),
    template: plan.template,
    pluginCount: plan.plugins.length,
    contents,
    entry: entry in contents ? entry : MANIFEST_FILE in contents ? MANIFEST_FILE : undefined,
  };
}

/** What the form holds; the folder the project goes into is kept by the extension, not the page. */
export interface FormValues {
  name: string;
  package: string;
  template: string;
  plugins: string[];
  python: string;
  docker: boolean;
}

function text(value: unknown): string | undefined {
  return typeof value === "string" ? value.trim() : undefined;
}

/**
 * Reads the values a page sent. Returns undefined for anything that is not the form: a
 * value of the wrong type, a template or a plugin the catalog does not have.
 */
export function readFormValues(value: unknown, catalog: Catalog): FormValues | undefined {
  if (typeof value !== "object" || value === null) {
    return undefined;
  }
  const record = value as Record<string, unknown>;
  const name = text(record.name);
  const packageName = text(record.package);
  const template = text(record.template);
  const python = text(record.python);
  const plugins = record.plugins;
  if (
    name === undefined ||
    packageName === undefined ||
    template === undefined ||
    python === undefined ||
    typeof record.docker !== "boolean" ||
    !Array.isArray(plugins) ||
    !plugins.every((plugin): plugin is string => typeof plugin === "string")
  ) {
    return undefined;
  }
  const known = new Set(catalog.plugins.map((plugin) => plugin.name));
  if (!catalog.templates.some((candidate) => candidate.name === template) || !plugins.every((plugin) => known.has(plugin))) {
    return undefined;
  }
  return { name, package: packageName, template, plugins: [...new Set(plugins)], python, docker: record.docker };
}

/** The fields whose value goes to the command line as it was typed. */
export type FormField = "name" | "package" | "python";

/**
 * The first field whose value must not reach the command line, with the problem. Whether a
 * name is a valid project or package name is for `spakky init --dry-run` to say.
 */
export function formProblem(values: FormValues): { field: FormField; problem: NameProblem } | undefined {
  const name = nameProblem(values.name);
  if (name) {
    return { field: "name", problem: name };
  }
  for (const field of ["package", "python"] as const) {
    const problem = values[field] ? nameProblem(values[field]) : undefined;
    if (problem) {
      return { field, problem };
    }
  }
  return undefined;
}
