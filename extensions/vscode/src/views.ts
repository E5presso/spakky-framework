import * as path from "path";
import * as vscode from "vscode";
import { Catalog, CheckReport, Route, configuredRun } from "./cliModel";
import { categoryOf, frameworkVersion, isCommunity, listSource, PluginRow, pluginSections, versionWarnings } from "./pluginGroups";
import { findingWords } from "./findings";
import { Project, ProjectsState } from "./projects";
import { groupRoutes, handlerOf, hasRequest, opensInBrowser, titleOf } from "./routeGroups";
import { AppStatus } from "./runState";
import { localized, t } from "./text";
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
const FOCUS_PLUGINS_COMMAND = "spakky.plugins.focus";
const PYPI_PROJECT = "https://pypi.org/project/";
const CORE_CATEGORY = "core";
/** Codicon of a plugin published outside the Spakky repository. */
export const COMMUNITY_ICON = "unverified";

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

function appRows(project: Project, status: AppStatus): ViewRow[] {
  const id = `project:${project.directory}/app`;
  const run = configuredRun(project.info);
  if (!run) {
    return [
      new Row<RowData>(
        id,
        t("Application"),
        [],
        {
          description: t("not set up"),
          icon: "warning",
          color: WARNING_COLOR,
          context: "spakky.app.unconfigured",
          tooltip: t(
            "pyproject.toml has no [tool.spakky.run]. Add it with kind and target to start the application from here.",
          ),
        },
        { project },
      ),
    ];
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
  // The address has a row of its own below: next to the state it would be cut off.
  notes.push(run.kind);
  const tooltip = new vscode.MarkdownString(
    [`**${run.target}** — \`${run.kind}\``, notes.slice(0, -1).join(" · ")].join("\n\n"),
  );
  return [
    new Row<RowData>(
      id,
      run.target,
      [],
      { description: notes.join(" · "), icon: state.icon, color: state.color, context: `spakky.app.${status.state}`, tooltip },
      { project },
    ),
    ...addressRows(id, status),
  ];
}

/** The address of a running application, as a row that opens it in a browser. */
function addressRows(id: string, status: AppStatus): ViewRow[] {
  if (status.state !== "running" || !status.url) {
    return [];
  }
  return [
    new Row<RowData>(`${id}/address`, status.url, [], {
      icon: "link-external",
      color: "textLink.foreground",
      context: "spakky.app.address",
      tooltip: t("Open {0} in a browser", status.url),
    }).runs("vscode.open", t("Open in Browser"), vscode.Uri.parse(status.url)),
  ];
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
    // The row has room for the rule and what it is about; the sentence and the whole path are in the tooltip.
    const words = findingWords(diagnostic);
    const row = new Row<RowData>(`${id}/${index}:${diagnostic.path}:${diagnostic.line}`, words.title, [], {
      description: `${path.posix.basename(diagnostic.path)}:${diagnostic.line}`,
      icon: look.icon,
      color: look.color,
      tooltip: new vscode.MarkdownString(
        [words.sentence, `\`${diagnostic.path}:${diagnostic.line}:${diagnostic.column}\``].join("\n\n"),
      ),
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

/** What the project is built on, one fact a row: next to the project's name they would be cut off. */
function factRows(id: string, project: Project): ViewRow[] {
  const info = project.info;
  const python = info.python.pinned ?? info.python.requires;
  const spakky = frameworkVersion(info);
  const rows: ViewRow[] = [];
  if (python) {
    rows.push(
      new Row<RowData>(`${id}/python`, "Python", [], {
        description: python,
        icon: "code",
        color: MUTED_COLOR,
        tooltip: info.python.pinned ? t("Pinned by .python-version") : t("requires-python of pyproject.toml"),
      }),
    );
  }
  if (spakky) {
    rows.push(
      new Row<RowData>(`${id}/spakky`, "Spakky", [], {
        description: spakky,
        icon: "versions",
        color: MUTED_COLOR,
        tooltip: info.packages_from ? t("Version from {0}", info.packages_from) : undefined,
      }),
    );
  }
  rows.push(
    new Row<RowData>(
      `${id}/plugins`,
      t("Plugins"),
      [],
      {
        description: info.plugins.length > 0 ? info.plugins.join(", ") : t("none"),
        icon: "extensions",
        color: MUTED_COLOR,
        tooltip: t("Open the Plugins view"),
      },
      { project },
    ).runs(FOCUS_PLUGINS_COMMAND, t("Open the Plugins view")),
  );
  return rows;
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
    ...appRows(project, status),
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
    ...factRows(id, project),
  ];
  const tooltip = new vscode.MarkdownString(
    [`**${project.name}**${info.version ? ` ${info.version}` : ""}`, `\`${project.directory}\``, summary]
      .filter(Boolean)
      .join("\n\n"),
  );
  return new Row<RowData>(
    id,
    project.name,
    children,
    { description: info.version ?? undefined, icon: "folder-library", context: "spakky.project", expanded: true, tooltip },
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
  HEAD: { icon: "eye", color: "charts.foreground" },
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
  // A row without a path is named by its method, with its class after it: the two together would be cut off.
  const named = !route.path && route.controller && route.handler ? route.handler : title;
  // The path is the label, so every path starts in the same column; the icon and the first
  // word after it say the method. The whole handler is in the tooltip.
  const label = route.path ? title : named;
  const notes = [
    route.path ? method : "",
    route.path ? (route.handler ?? "") : named === title ? "" : (route.controller ?? ""),
    route.detail ?? "",
    route.resolved ? "" : t("path not a literal"),
  ];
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
  const lines = [`**${[method, title].filter(Boolean).join(" ")}**`, `\`${handlerOf(route)}\``, route.detail ?? "", where];
  const row = new Row<RowData>(
    id,
    label,
    [],
    {
      description: notes.filter(Boolean).join(" · "),
      icon: look.icon,
      color: look.color,
      context: context.join("."),
      tooltip: new vscode.MarkdownString(lines.filter(Boolean).join("\n\n")),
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
    const running = isRunning(project.directory);
    const groups = groupRoutes(project.routes, filter).map((group) => {
      const base = `routes:${project.directory}/${group.kind.kind}`;
      // What a plugin registers goes below the project's own routes, closed unless a filter is looking for it.
      const provided = group.provided.map(
        (plugin) =>
          new Row<RowData>(
            `${base}/provided:${plugin.by}`,
            t("Provided by {0}", plugin.by),
            plugin.routes.map((route, index) => routeRow(project, route, index, running)),
            { description: `${plugin.routes.length}`, icon: "package", color: MUTED_COLOR, expanded: filter !== "" },
            { project },
          ),
      );
      return new Row<RowData>(
        base,
        t(group.kind.label),
        [...group.routes.map((route, index) => routeRow(project, route, index, running)), ...provided],
        { description: `${group.routes.length}`, icon: group.kind.icon, expanded: true },
        { project },
      );
    });
    const count = groupRoutes(project.routes, filter).reduce(
      (total, group) => total + group.routes.length + group.provided.reduce((sum, plugin) => sum + plugin.routes.length, 0),
      0,
    );
    return new Row<RowData>(
      `routes:${project.directory}`,
      project.name,
      groups,
      { description: counted(count, "{0} entry point", "{0} entry points"), icon: "folder-library", expanded: true },
      { project },
    );
  });
  return several ? rows.filter((row) => row.children.length > 0 || !filter) : (rows[0]?.children ?? []);
}

function pluginRow(project: Project, row: PluginRow, catalog: Catalog): ViewRow {
  const item = row.package;
  const core = item.category === CORE_CATEGORY;
  const community = isCommunity(item);
  // A row of what the project has says its version; a row of what it can add says what it is.
  const description = row.installed
    ? [row.version ?? "", row.transitive ? t("transitive") : "", community ? t("community") : ""].filter(Boolean).join(" · ")
    : [community ? t("community") : "", localized(item.description)].filter(Boolean).join(" · ");
  const lines = [
    `**${item.name}**${row.version ? ` \`${row.version}\`` : ""}`,
    localized(item.description),
    `$(package) [${item.package}](${PYPI_PROJECT}${item.package}/)`,
  ];
  if (community) {
    lines.push(`$(${COMMUNITY_ICON}) ${t("Community plugin: the Spakky project has not verified it.")}`);
  }
  if (row.transitive) {
    lines.push(`$(indent) ${t("Installed because another package needs it; pyproject.toml does not name it.")}`);
  }
  if (item.needs_service) {
    lines.push(`$(server) ${t("An application with this plugin connects to {0} when it starts.", item.needs_service)}`);
  }
  if (item.core.length > 0) {
    lines.push(`$(add) ${t("Comes with: {0}", item.core.join(", "))}`);
  }
  if (item.env.length > 0) {
    lines.push(`**${t("Environment variables")}**\n\n${item.env.map((variable) => `- \`${variable.name}\``).join("\n")}`);
  }
  const context = row.installed ? (row.transitive ? "spakky.plugin.transitive" : "spakky.plugin.installed") : "spakky.plugin.available";
  return new Row<RowData>(
    `plugins:${project.directory}/${row.installed ? "installed" : "available"}/${item.package}`,
    item.name,
    [],
    {
      description,
      icon: row.transitive ? "indent" : community ? COMMUNITY_ICON : item.needs_service ? "server" : categoryOf(catalog, item.category).icon,
      // The plugins the project chose stand out; what came along with them, and what it does not have, is dimmed.
      color: row.installed && !core && !row.transitive ? undefined : MUTED_COLOR,
      context,
      tooltip: new vscode.MarkdownString(lines.join("\n\n"), true),
    },
    { project, plugin: row },
  );
}

/** Rows of the Plugins view: what a project has in one list, and what it can add by category. */
export function pluginRows(projects: readonly Project[], catalog: Catalog): ViewRow[] {
  const several = projects.length > 1;
  // Where the list of what can be added came from, and why not from the network when it did not.
  const source = listSource(catalog).map((line) => t(line.text, ...line.values));
  const rows = projects.map((project) => {
    const sections = pluginSections(catalog, project.info, project.installed);
    const base = `plugins:${project.directory}`;
    const installed = new Row<RowData>(
      `${base}/installed`,
      t("Installed"),
      sections.installed.map((row) => pluginRow(project, row, catalog)),
      { description: `${sections.installedCount}`, icon: "pass", expanded: true, context: "spakky.plugins.installed" },
      { project },
    );
    const available = new Row<RowData>(
      `${base}/available`,
      t("Available"),
      sections.available.map(
        (category) =>
          new Row<RowData>(
            `${base}/available/category:${category.category}`,
            categoryOf(catalog, category.category).title,
            category.rows.map((row) => pluginRow(project, row, catalog)),
            { description: `${category.rows.length}`, icon: categoryOf(catalog, category.category).icon, expanded: false },
            { project },
          ),
      ),
      {
        description: `${sections.availableCount}`,
        icon: "cloud-download",
        expanded: true,
        context: "spakky.plugins.available",
        tooltip: source.length > 0 ? new vscode.MarkdownString(source.join("\n\n")) : undefined,
      },
      { project },
    );
    return new Row<RowData>(
      base,
      project.name,
      [installed, available],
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
