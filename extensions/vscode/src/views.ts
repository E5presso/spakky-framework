import * as path from "path";
import * as vscode from "vscode";
import { CheckReport, Route } from "./cliModel";
import { categoryIcon, categoryTitle, frameworkVersion, PluginRow, pluginSections, versionWarnings } from "./pluginGroups";
import { Project, ProjectsState } from "./projects";
import { groupRoutes, handlerOf, hasRequest, opensInBrowser, titleOf } from "./routeGroups";
import { AppStatus } from "./runState";
import { t } from "./text";
import { Row } from "./tree";

/** What the commands of a row work on. */
export interface RowData {
  project?: Project;
  route?: Route;
  plugin?: PluginRow;
}

export type ViewRow = Row<RowData>;

const WARNING_COLOR = "list.warningForeground";
const ERROR_COLOR = "list.errorForeground";
const RUNNING_COLOR = "testing.iconPassed";
const MUTED_COLOR = "descriptionForeground";

function plugins(count: number): string {
  return count === 1 ? t("{0} plugin", count) : t("{0} plugins", count);
}

function counted(count: number, one: string, many: string): string {
  return count === 1 ? t(one, count) : t(many, count);
}

/** `1 error · 2 warnings`, or the words for a check that found nothing. */
export function checkSummary(report: CheckReport): string {
  const { errors, warnings, information, files } = report.summary;
  const parts: string[] = [];
  if (errors > 0) {
    parts.push(counted(errors, "{0} error", "{0} errors"));
  }
  if (warnings > 0) {
    parts.push(counted(warnings, "{0} warning", "{0} warnings"));
  }
  if (information > 0) {
    parts.push(t("{0} information", information));
  }
  return parts.length > 0 ? parts.join(" · ") : counted(files, "No problems in {0} file", "No problems in {0} files");
}

function fileCommand(row: ViewRow, directory: string, file: string, line: number): ViewRow {
  const position = new vscode.Position(Math.max(line - 1, 0), 0);
  return row.runs("vscode.open", t("Go to Definition"), vscode.Uri.file(path.join(directory, file)), {
    selection: new vscode.Range(position, position),
    preview: true,
  } satisfies vscode.TextDocumentShowOptions);
}

/** How each state of the application reads: icon, its colour, and the word after the run kind. */
const APP_STATES: Record<AppStatus["state"], { icon: string; color?: string; words: string }> = {
  stopped: { icon: "circle-large-outline", color: MUTED_COLOR, words: "Stopped" },
  starting: { icon: "loading~spin", words: "Starting" },
  running: { icon: "circle-filled", color: RUNNING_COLOR, words: "Running" },
  failed: { icon: "error", color: ERROR_COLOR, words: "Failed" },
};

/** English words of the application states; `t` receives them through `APP_STATES`. */
export const APP_STATE_WORDS = Object.values(APP_STATES).map((state) => state.words);

function appRow(project: Project, status: AppStatus): ViewRow {
  const id = `project:${project.directory}/app`;
  const run = project.info.run;
  if (!run) {
    return new Row<RowData>(
      id,
      t("Application"),
      [],
      {
        description: t("pyproject.toml has no [tool.spakky.run]"),
        icon: "warning",
        color: WARNING_COLOR,
        context: "spakky.app.unconfigured",
        tooltip: t("Add [tool.spakky.run] with kind and target to pyproject.toml to start the application from here."),
      },
      { project },
    );
  }
  const state = APP_STATES[status.state];
  const notes = [t(state.words)];
  if (status.state === "failed" && status.exitCode !== undefined) {
    notes[0] = t("Failed (exit code {0})", status.exitCode);
  }
  if (status.state !== "stopped" && status.debug) {
    notes.push(t("debugging"));
  }
  if (status.state !== "stopped" && status.watch) {
    notes.push(t("watching"));
  }
  if (status.state === "running" && status.url) {
    notes.push(status.url);
  }
  notes.push(run.kind);
  const tooltip = new vscode.MarkdownString(
    [`**${run.target}** — \`${run.kind}\``, notes.slice(0, -1).join(" · ")].join("\n\n"),
  );
  return new Row<RowData>(
    id,
    run.target,
    [],
    { description: notes.join(" · "), icon: state.icon, color: state.color, context: `spakky.app.${status.state}`, tooltip },
    { project },
  );
}

const SEVERITY_ICONS: Record<string, { icon: string; color?: string }> = {
  error: { icon: "error", color: ERROR_COLOR },
  warning: { icon: "warning", color: WARNING_COLOR },
  information: { icon: "info" },
};

function checkRow(project: Project, report: CheckReport | undefined, checking: boolean): ViewRow {
  const base = `project:${project.directory}/check`;
  // A view keeps a row of the same id as it was, so the row that gets children is another row: it opens.
  const id = report && report.diagnostics.length > 0 ? `${base}/found` : base;
  const diagnostics = (report?.diagnostics ?? []).map((diagnostic, index) => {
    const look = SEVERITY_ICONS[diagnostic.severity] ?? SEVERITY_ICONS.information;
    const row = new Row<RowData>(`${id}/${index}:${diagnostic.path}:${diagnostic.line}`, diagnostic.message, [], {
      description: `${diagnostic.path}:${diagnostic.line}`,
      icon: look.icon,
      color: look.color,
      tooltip: `${diagnostic.message}\n${diagnostic.path}:${diagnostic.line}:${diagnostic.column}`,
    });
    return fileCommand(row, project.directory, diagnostic.path, diagnostic.line);
  });
  let icon = "checklist";
  let color: string | undefined;
  let description = t("Not run yet");
  if (checking) {
    icon = "loading~spin";
    description = t("Checking…");
  } else if (report) {
    description = checkSummary(report);
    if (report.summary.errors > 0) {
      icon = "error";
      color = ERROR_COLOR;
    } else if (report.summary.warnings > 0) {
      icon = "warning";
      color = WARNING_COLOR;
    } else {
      icon = "pass";
      color = RUNNING_COLOR;
    }
  }
  return new Row<RowData>(
    id,
    t("Check"),
    diagnostics,
    {
      description,
      icon,
      color,
      context: "spakky.check",
      expanded: true,
      tooltip: t("Pod injection and event flow, as spakky check reports them."),
    },
    { project },
  );
}

function projectRow(project: Project, status: AppStatus, report: CheckReport | undefined, checking: boolean): ViewRow {
  const id = `project:${project.directory}`;
  const info = project.info;
  const python = info.python.pinned ?? info.python.requires;
  const spakky = frameworkVersion(info);
  const summary = [python ? `Python ${python}` : "", spakky ? `Spakky ${spakky}` : "", plugins(info.plugins.length)]
    .filter(Boolean)
    .join(" · ");
  const warnings = versionWarnings(project.cliVersion, info).map(
    (warning, index) =>
      new Row<RowData>(`${id}/warning:${index}`, t(warning.text, ...warning.values), [], {
        icon: "warning",
        color: WARNING_COLOR,
        tooltip: t(warning.text, ...warning.values),
      }),
  );
  const image = [info.name, info.version].filter(Boolean).join(":");
  const children = [
    ...warnings,
    appRow(project, status),
    checkRow(project, report, checking),
    new Row<RowData>(
      `${id}/tests`,
      t("Tests"),
      [],
      { description: "pytest", icon: "beaker", context: "spakky.tests", tooltip: t("Runs spakky test in a terminal.") },
      { project },
    ),
    new Row<RowData>(
      `${id}/image`,
      t("Container image"),
      [],
      {
        description: image,
        icon: "package",
        context: "spakky.image",
        tooltip: t("Builds the image with spakky image; a Dockerfile is written when the project has none."),
      },
      { project },
    ),
  ];
  const tooltip = new vscode.MarkdownString(
    [
      `**${project.name}**${info.version ? ` ${info.version}` : ""}`,
      `\`${project.directory}\``,
      summary,
      info.plugins.length > 0 ? info.plugins.join(", ") : "",
    ]
      .filter(Boolean)
      .join("\n\n"),
  );
  return new Row<RowData>(
    id,
    project.name,
    children,
    { description: summary, icon: "folder-library", context: "spakky.project", expanded: true, tooltip },
    { project },
  );
}

/** Rows of the Dashboard: one project with its application, check, tests and image below it. */
export function dashboardRows(
  projects: readonly Project[],
  statusOf: (directory: string) => AppStatus,
  checks: ReadonlyMap<string, CheckReport>,
  checking: ReadonlySet<string>,
): ViewRow[] {
  return projects.map((project) =>
    projectRow(project, statusOf(project.directory), checks.get(project.directory), checking.has(project.directory)),
  );
}

/** Icon and colour of an HTTP method; the colours are the chart colours of the theme. */
const METHODS: Record<string, { icon: string; color: string }> = {
  GET: { icon: "arrow-down", color: "charts.green" },
  HEAD: { icon: "arrow-down", color: "charts.green" },
  OPTIONS: { icon: "question", color: "charts.purple" },
  POST: { icon: "add", color: "charts.blue" },
  PUT: { icon: "replace", color: "charts.orange" },
  PATCH: { icon: "edit", color: "charts.yellow" },
  DELETE: { icon: "trash", color: "charts.red" },
};

function routeRow(project: Project, route: Route, index: number, running: boolean): ViewRow {
  const id = `routes:${project.directory}/${route.kind}/${index}:${route.method ?? ""}:${titleOf(route)}`;
  const title = titleOf(route);
  const method = route.method ?? "";
  const label = method && route.path ? `${method} ${title}` : title;
  const notes = [route.path ? handlerOf(route) : "", route.detail ?? "", route.resolved ? "" : t("path not a literal")];
  const look = METHODS[method] ?? { icon: route.file ? "symbol-method" : "package", color: undefined };
  const context = ["spakky.route"];
  if (running && opensInBrowser(route)) {
    context.push("browser");
  }
  if (running && hasRequest(route)) {
    context.push("request");
  }
  if (route.path) {
    context.push("path");
  }
  const where = route.file ? `${route.file}:${route.line}` : t("Registered by {0}", route.provided_by ?? "");
  const row = new Row<RowData>(
    id,
    label,
    [],
    {
      description: notes.filter(Boolean).join(" · "),
      icon: look.icon,
      color: route.file ? look.color : MUTED_COLOR,
      context: context.join("."),
      tooltip: new vscode.MarkdownString(`**${[method, title].filter(Boolean).join(" ")}**\n\n${handlerOf(route)}\n\n\`${where}\``),
    },
    { project, route },
  );
  return route.file && route.line ? fileCommand(row, project.directory, route.file, route.line) : row;
}

/** Rows of the Endpoints view: the kinds of entry point, each with its routes. */
export function endpointRows(
  projects: readonly Project[],
  filter: string,
  isRunning: (directory: string) => boolean,
): ViewRow[] {
  const several = projects.length > 1;
  const rows = projects.map((project) => {
    const groups = groupRoutes(project.routes, filter).map(
      (group) =>
        new Row<RowData>(
          `routes:${project.directory}/${group.kind.kind}`,
          t(group.kind.label),
          group.routes.map((route, index) => routeRow(project, route, index, isRunning(project.directory))),
          { description: `${group.routes.length}`, icon: group.kind.icon, expanded: true },
          { project },
        ),
    );
    return new Row<RowData>(
      `routes:${project.directory}`,
      project.name,
      groups,
      {
        description: counted(
          groups.reduce((total, group) => total + group.children.length, 0),
          "{0} entry point",
          "{0} entry points",
        ),
        icon: "folder-library",
        expanded: true,
      },
      { project },
    );
  });
  return several ? rows.filter((row) => row.children.length > 0 || !filter) : (rows[0]?.children ?? []);
}

function pluginRow(project: Project, row: PluginRow): ViewRow {
  const item = row.package;
  const notes = [
    row.version ?? "",
    row.transitive ? t("with another package") : "",
    item.needs_service ? t("needs a running {0}", item.needs_service) : "",
    item.description,
  ];
  const lines = [`**${item.name}** — \`${item.package}\`${row.version ? ` ${row.version}` : ""}`, item.description];
  if (item.needs_service) {
    lines.push(`$(warning) ${t("An application with this plugin connects to {0} when it starts.", item.needs_service)}`);
  }
  if (item.core.length > 0) {
    lines.push(t("Comes with: {0}", item.core.join(", ")));
  }
  if (item.env.length > 0) {
    lines.push(item.env.map((variable) => `\`${variable.name}\``).join("  \n"));
  }
  const context = row.installed ? (row.transitive ? "spakky.plugin.transitive" : "spakky.plugin.installed") : "spakky.plugin.available";
  return new Row<RowData>(
    `plugins:${project.directory}/${row.installed ? "installed" : "available"}/${item.package}`,
    item.name,
    [],
    {
      description: notes.filter(Boolean).join(" · "),
      icon: item.needs_service ? "server" : categoryIcon(item.category),
      color: row.installed ? undefined : MUTED_COLOR,
      context,
      tooltip: new vscode.MarkdownString(lines.join("\n\n"), true),
    },
    { project, plugin: row },
  );
}

/** Rows of the Plugins view: what a project has and what it can add, by category. */
export function pluginRows(projects: readonly Project[], catalog: Parameters<typeof pluginSections>[0]): ViewRow[] {
  const several = projects.length > 1;
  const rows = projects.map((project) => {
    const sections = pluginSections(catalog, project.info);
    const section = (key: "installed" | "available", title: string, icon: string, count: number, open: boolean) =>
      new Row<RowData>(
        `plugins:${project.directory}/${key}`,
        t(title),
        sections[key].map(
          (category) =>
            new Row<RowData>(
              `plugins:${project.directory}/${key}/category:${category.category}`,
              t(categoryTitle(category.category)),
              category.rows.map((row) => pluginRow(project, row)),
              { description: `${category.rows.length}`, icon: categoryIcon(category.category), expanded: open },
              { project },
            ),
        ),
        { description: `${count}`, icon, expanded: true, context: `spakky.plugins.${key}` },
        { project },
      );
    return new Row<RowData>(
      `plugins:${project.directory}`,
      project.name,
      [
        section("installed", "Installed", "pass", sections.installedCount, true),
        section("available", "Available", "cloud-download", sections.availableCount, false),
      ],
      { description: plugins(project.info.plugins.length), icon: "folder-library", expanded: true },
      { project },
    );
  });
  return several ? rows : (rows[0]?.children ?? []);
}

/** English words of the sections; `t` receives them through `pluginRows`. */
export const SECTION_TITLES = ["Installed", "Available"];

/** The message a view shows above its rows, for a state that has none. */
export function stateMessage(state: ProjectsState): string | undefined {
  return state === "loading" ? t("Reading the projects of this workspace…") : undefined;
}
