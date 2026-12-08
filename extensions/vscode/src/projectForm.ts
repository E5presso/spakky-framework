import { Catalog, CatalogPackage, InitReport } from "./cliModel";
import { NameProblem, nameProblem } from "./names";

/** One plugin of the new-project form. */
export interface PluginChoice {
  name: string;
  description: string;
  /** The server an application with it needs running, if any. */
  needsService?: string;
}

/** The plugins of one category, in the order of the catalog. */
export interface PluginGroup {
  category: string;
  plugins: PluginChoice[];
}

export interface TemplateChoice {
  name: string;
  description: string;
  icon: string;
  /** Plugins the template brings; the form shows them selected and locked. */
  plugins: string[];
  /** `asgi`, `celery` or `module`. */
  runKind: string;
  /** The program that kind starts, such as `uvicorn`. */
  runProgram: string;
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
      group = { category: plugin.category, plugins: [] };
      groups.push(group);
    }
    group.plugins.push(choice(plugin));
  }
  const templates = catalog.templates.map((template) => {
    const kind = catalog.run.find((candidate) => candidate.kind === template.run.kind);
    return {
      name: template.name,
      description: template.description,
      icon: template.icon,
      plugins: template.plugins,
      runKind: template.run.kind,
      runProgram: kind?.command[0] ?? template.run.kind,
    };
  });
  return { templates, groups };
}

function choice(plugin: CatalogPackage): PluginChoice {
  return { name: plugin.name, description: plugin.description, needsService: plugin.needs_service };
}

/** One row of the preview of the files a project will hold. */
export interface FileRow {
  name: string;
  /** How many folders deep the row is. */
  depth: number;
  folder: boolean;
}

interface Folder {
  folders: Map<string, Folder>;
  files: string[];
}

/**
 * Turns the paths of `spakky init --dry-run` into the rows of a file tree: folders before
 * files, each by name, and a folder that only holds one folder joined with it (`src/shop`).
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
    folder.files.push(parts[parts.length - 1]);
  }
  const rows: FileRow[] = [];
  const walk = (folder: Folder, depth: number): void => {
    for (const name of [...folder.folders.keys()].sort()) {
      let label = name;
      let inner = folder.folders.get(name)!;
      while (inner.files.length === 0 && inner.folders.size === 1) {
        const [only] = inner.folders.keys();
        label += `/${only}`;
        inner = inner.folders.get(only)!;
      }
      rows.push({ name: label, depth, folder: true });
      walk(inner, depth + 1);
    }
    for (const name of [...folder.files].sort()) {
      rows.push({ name, depth, folder: false });
    }
  };
  walk(root, 0);
  return rows;
}

/** What the preview of the form shows about a project that would be created. */
export interface Preview {
  project: string;
  package: string;
  directory: string;
  python: string;
  run: string;
  files: FileRow[];
  fileCount: number;
  dependencies: string[];
  devDependencies: string[];
}

export function preview(plan: InitReport): Preview {
  return {
    project: plan.project,
    package: plan.package,
    directory: plan.directory,
    python: plan.python,
    run: `${plan.run.kind} · ${plan.run.target}`,
    files: fileRows(plan.files),
    fileCount: plan.files.length,
    dependencies: plan.dependencies,
    devDependencies: plan.dev_dependencies,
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
