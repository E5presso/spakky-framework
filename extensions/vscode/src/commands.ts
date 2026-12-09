import * as path from "path";
import * as vscode from "vscode";
import { Cli, CliError } from "./cli";
import { CatalogKind, GenerateReport } from "./cliModel";
import { CATEGORY_TITLES, fileToOpen, groupKinds, missingPlugins, pathArgument, pluginToAdd } from "./generateKinds";
import { isImageTag, NAME_PROBLEMS, nameProblem } from "./names";
import { categoryOf, isCommunity } from "./pluginGroups";
import { Project, ProjectStore } from "./projects";
import { curlOf, urlOf } from "./routeGroups";
import { Runner } from "./runner";
import { INSTALL_COMMAND } from "./server";
import { localized, t } from "./text";
import { checkSummary, COMMUNITY_ICON, ViewRow } from "./views";

const SHOW_OUTPUT = "Show Output";
const COPY_INSTALL_COMMAND = "Copy Install Command";
const COPY_UPDATE_COMMAND = "Copy Update Command";
/** Updates the spakky-cli a project pins, when it is older than the extension. */
const UPDATE_COMMAND = "uv add --dev spakky-cli --upgrade-package spakky-cli";
const ADD_PLUGIN = "Add Plugin";
const NEW_PROJECT = "New Project";
const REMOVE = "Remove";
const FIND_IMPORTS = "Find Imports";
const OPEN_PROBLEMS = "Open Problems";
const CHECK_AGAIN = "Check Again";
const VALIDATION_DELAY_MS = 250;
const GENERATE_PREFIX = "spakky.generate.";
const ENGINES = ["docker", "podman"];
const ENGINE_STATE = "spakky.imageEngine";
const PLUGIN_IMPORT = "spakky.plugins.";
const DASHBOARD_VIEW = "spakky.dashboard";

/** What the commands work with. */
export interface Tools {
  cli: Cli;
  store: ProjectStore;
  runner: Runner;
  output: vscode.OutputChannel;
  state: vscode.Memento;
}

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

/**
 * Shows why a command failed, in the command's own words, with what to do next.
 * Returns the label of the button that was pressed.
 */
export async function showFailure(tools: Tools, error: unknown, ...actions: string[]): Promise<string | undefined> {
  if (error instanceof CliError && error.kind === "cancelled") {
    return undefined;
  }
  if (error instanceof CliError && error.kind === "missing") {
    const choice = await vscode.window.showErrorMessage(
      t('Spakky: the spakky executable was not found. Run "{0}" in the project, or set spakky.languageServer.command.', INSTALL_COMMAND),
      t(COPY_INSTALL_COMMAND),
      t(SHOW_OUTPUT),
    );
    if (choice === t(COPY_INSTALL_COMMAND)) {
      await vscode.env.clipboard.writeText(INSTALL_COMMAND);
    }
    if (choice === t(SHOW_OUTPUT)) {
      tools.output.show();
    }
    return undefined;
  }
  const choice = await vscode.window.showErrorMessage(`Spakky: ${messageOf(error)}`, ...actions.map((action) => t(action)), t(SHOW_OUTPUT));
  if (choice === t(SHOW_OUTPUT)) {
    tools.output.show();
    return undefined;
  }
  return actions.find((action) => t(action) === choice);
}

/** The project a command is for: the row's, the only one, or the one the user picks. */
async function pickProject(tools: Tools, row?: ViewRow, title?: string): Promise<Project | undefined> {
  if (row?.data?.project) {
    return row.data.project;
  }
  if (tools.store.state === "loading") {
    await tools.store.refresh();
  }
  const projects = tools.store.projects;
  if (projects.length === 0 && tools.store.state === "outdated") {
    const choice = await vscode.window.showWarningMessage(
      t('Spakky: the spakky this editor runs is older than this extension. Run "{0}" in the project.', UPDATE_COMMAND),
      t(COPY_UPDATE_COMMAND),
      t(SHOW_OUTPUT),
    );
    if (choice === t(COPY_UPDATE_COMMAND)) {
      await vscode.env.clipboard.writeText(UPDATE_COMMAND);
    }
    if (choice === t(SHOW_OUTPUT)) {
      tools.output.show();
    }
    return undefined;
  }
  if (projects.length === 0) {
    const choice = await vscode.window.showInformationMessage(
      t("Spakky: no project in this workspace. A project has [tool.spakky] in its pyproject.toml."),
      t(NEW_PROJECT),
    );
    if (choice === t(NEW_PROJECT)) {
      await vscode.commands.executeCommand("spakky.newProject");
    }
    return undefined;
  }
  if (projects.length === 1) {
    return projects[0];
  }
  const active = vscode.window.activeTextEditor?.document.uri.fsPath;
  const nearest = active ? tools.store.projectOf(active) : undefined;
  const picked = await vscode.window.showQuickPick(
    [...projects]
      .sort((left, right) => Number(right === nearest) - Number(left === nearest))
      .map((project) => ({
        label: `$(folder-library) ${project.name}`,
        description: vscode.workspace.asRelativePath(project.directory),
        project,
      })),
    { title: title ?? t("Spakky: Choose a Project"), placeHolder: t("Project") },
  );
  return picked?.project;
}

function abortOn(token: vscode.CancellationToken): AbortSignal {
  const controller = new AbortController();
  token.onCancellationRequested(() => controller.abort());
  return controller.signal;
}

/** Runs something that starts `uv`, with a notification that shows its last line and can cancel it. */
function withUv<T>(title: string, work: (progress: { onLog: (line: string) => void; signal: AbortSignal }) => Promise<T>): Thenable<T> {
  return vscode.window.withProgress(
    { location: vscode.ProgressLocation.Notification, title, cancellable: true },
    (progress, token) =>
      work({
        signal: abortOn(token),
        onLog: (line) => {
          if (line.trim()) {
            progress.report({ message: line.trim() });
          }
        },
      }),
  );
}

// ---------------------------------------------------------------------------
// Plugins
// ---------------------------------------------------------------------------

async function addPlugins(tools: Tools, project: Project, names: readonly string[]): Promise<boolean> {
  try {
    const report = await withUv(t("Adding {0} to {1}", names.join(", "), project.name), (progress) =>
      tools.cli.add(project.directory, names, progress),
    );
    await tools.store.refresh();
    const added = report.added.length > 0 ? t("Added {0}.", report.added.join(", ")) : t("Nothing to add: {0} already there.", report.unchanged.join(", "));
    const env = report.env.length > 0 ? " " + t("{0} variables were written to .env.example.", report.env.length) : "";
    void vscode.window.showInformationMessage(`Spakky: ${added}${env}`);
    if (report.community && report.community.length > 0) {
      void vscode.window.showWarningMessage(
        t("Spakky: {0} is a community plugin. The Spakky project has not verified it.", report.community.join(", ")),
      );
    }
    return true;
  } catch (error) {
    await showFailure(tools, error);
    return false;
  }
}

/** `Spakky: Add Plugins...`: several at once, grouped by category. */
async function chooseAndAddPlugins(tools: Tools, row?: ViewRow): Promise<void> {
  const project = await pickProject(tools, row);
  if (!project) {
    return;
  }
  let catalog;
  try {
    catalog = await tools.cli.catalog();
  } catch (error) {
    await showFailure(tools, error);
    return;
  }
  const installed = new Set(project.info.packages.map((item) => item.name));
  type Item = vscode.QuickPickItem & { name?: string };
  const items: Item[] = [];
  let category = "";
  for (const item of [...catalog.plugins, ...catalog.core]) {
    if (installed.has(item.package)) {
      continue;
    }
    if (item.category !== category) {
      category = item.category;
      items.push({ label: categoryOf(catalog, category).title, kind: vscode.QuickPickItemKind.Separator });
    }
    const notes = [
      isCommunity(item) ? `$(${COMMUNITY_ICON}) ${t("community, not verified by the Spakky project")}` : "",
      item.needs_service ? `$(server) ${t("needs a running {0}", item.needs_service)}` : "",
    ].filter(Boolean);
    items.push({
      label: item.name,
      description: notes.length > 0 ? notes.join("  ") : undefined,
      detail: localized(item.description),
      name: item.name,
    });
  }
  if (items.length === 0) {
    void vscode.window.showInformationMessage(t("Spakky: {0} already has every plugin.", project.name));
    return;
  }
  const picked = await vscode.window.showQuickPick(items, {
    title: t("Spakky: Add Plugins to {0}", project.name),
    placeHolder: t("Plugins to add"),
    canPickMany: true,
    matchOnDescription: true,
    matchOnDetail: true,
  });
  const names = (picked ?? []).flatMap((item) => (item.name ? [item.name] : []));
  if (names.length > 0) {
    await addPlugins(tools, project, names);
  }
}

async function removePlugin(tools: Tools, row?: ViewRow): Promise<void> {
  const project = row?.data?.project;
  const plugin = row?.data?.plugin;
  if (!project || !plugin) {
    return;
  }
  const name = plugin.package.name;
  const confirmed = await vscode.window.showWarningMessage(
    t("Remove {0} from {1}?", name, project.name),
    {
      modal: true,
      detail: t("spakky remove takes the package out of pyproject.toml and its variables out of .env.example. Your source files are not changed."),
    },
    t(REMOVE),
  );
  if (confirmed !== t(REMOVE)) {
    return;
  }
  try {
    const report = await withUv(t("Removing {0} from {1}", name, project.name), (progress) =>
      tools.cli.remove(project.directory, [name], progress),
    );
    await tools.store.refresh();
    const lines = [
      report.removed.length > 0 ? t("Removed {0}.", report.removed.join(", ")) : t("{0} was not a dependency.", name),
      report.kept_core.length > 0 ? t("Kept the core packages it came with: {0}.", report.kept_core.join(", ")) : "",
      t("Imports of {0} in your source are not removed: delete them yourself.", `${PLUGIN_IMPORT}${name}`),
    ];
    const choice = await vscode.window.showInformationMessage(`Spakky: ${lines.filter(Boolean).join(" ")}`, t(FIND_IMPORTS));
    if (choice === t(FIND_IMPORTS)) {
      await vscode.commands.executeCommand("workbench.action.findInFiles", {
        query: `${PLUGIN_IMPORT}${name.replace(/-/g, "_")}`,
        triggerSearch: true,
        filesToInclude: vscode.workspace.asRelativePath(project.directory, false) === project.directory ? "" : vscode.workspace.asRelativePath(project.directory, false),
      });
    }
  } catch (error) {
    await showFailure(tools, error);
  }
}

// ---------------------------------------------------------------------------
// Generate
// ---------------------------------------------------------------------------

async function pickKind(kinds: readonly CatalogKind[]): Promise<CatalogKind | undefined> {
  type Item = vscode.QuickPickItem & { kind_?: CatalogKind };
  const items: Item[] = [];
  for (const group of groupKinds(kinds)) {
    items.push({ label: t(CATEGORY_TITLES[group.category] ?? group.category), kind: vscode.QuickPickItemKind.Separator });
    for (const kind of group.kinds) {
      items.push({
        label: `$(${kind.icon}) ${kind.name}`,
        description: kind.directory ? `${kind.directory}/` : undefined,
        detail: localized(kind.description),
        kind_: kind,
      });
    }
  }
  const picked = await vscode.window.showQuickPick(items, {
    title: t("Spakky: New..."),
    placeHolder: t("What to generate"),
    matchOnDescription: true,
    matchOnDetail: true,
  });
  return picked?.kind_;
}

/** Asks for the name; while it is typed, `spakky generate --dry-run` says whether it can be created. */
function askName(tools: Tools, kind: CatalogKind, project: Project, target: string | undefined): Promise<GenerateReport | undefined> {
  return new Promise((resolve) => {
    const input = vscode.window.createInputBox();
    input.title = t("Spakky: New {0}", kind.name);
    input.prompt = localized(kind.description);
    input.placeholder = t("Name, such as Order or order_line");
    let plan: GenerateReport | undefined;
    let timer: NodeJS.Timeout | undefined;
    let turn = 0;
    const validate = (value: string) => {
      clearTimeout(timer);
      plan = undefined;
      const mine = ++turn;
      const problem = nameProblem(value);
      if (problem) {
        input.validationMessage = value ? t(NAME_PROBLEMS[problem]) : undefined;
        return;
      }
      timer = setTimeout(async () => {
        try {
          const report = await tools.cli.generate({ kind: kind.name, name: value.trim(), project: project.directory, path: target }, true);
          if (mine === turn) {
            plan = report;
            input.validationMessage = {
              message: t("Creates {0}: {1}", report.name, report.files.join(", ")),
              severity: vscode.InputBoxValidationSeverity.Info,
            };
          }
        } catch (error) {
          if (mine === turn) {
            input.validationMessage = { message: messageOf(error), severity: vscode.InputBoxValidationSeverity.Error };
          }
        }
      }, VALIDATION_DELAY_MS);
    };
    input.onDidChangeValue(validate);
    input.onDidAccept(async () => {
      const value = input.value.trim();
      if (nameProblem(value)) {
        validate(input.value);
        return;
      }
      clearTimeout(timer);
      turn++;
      input.busy = true;
      try {
        // The plan of exactly what was typed last, whether or not the check after the last key finished.
        plan = await tools.cli.generate({ kind: kind.name, name: value, project: project.directory, path: target }, true);
        resolve(plan);
        input.hide();
      } catch (error) {
        input.busy = false;
        const plugin = pluginToAdd(messageOf(error));
        if (plugin) {
          input.hide();
          resolve(undefined);
          const choice = await showFailure(tools, error, ADD_PLUGIN);
          if (choice === ADD_PLUGIN && (await addPlugins(tools, project, [plugin]))) {
            await generate(tools, kind.name, vscode.Uri.file(target ? path.join(project.directory, target) : project.directory));
          }
          return;
        }
        input.validationMessage = { message: messageOf(error), severity: vscode.InputBoxValidationSeverity.Error };
      }
    });
    input.onDidHide(() => {
      clearTimeout(timer);
      resolve(undefined);
      input.dispose();
    });
    input.show();
  });
}

/** The folder of the project a Dashboard row belongs to. */
function projectFolder(row: ViewRow | undefined): vscode.Uri | undefined {
  const directory = row?.data?.project?.directory;
  return directory ? vscode.Uri.file(directory) : undefined;
}

/**
 * `Spakky: New...`: picks a kind, asks for the name, shows the files and writes them.
 * `folder` is the explorer folder the command was called on, if any.
 */
export async function generate(tools: Tools, kindName?: string, folder?: vscode.Uri): Promise<GenerateReport | undefined> {
  if (tools.store.state === "loading") {
    await tools.store.refresh();
  }
  const from = folder?.fsPath ?? vscode.window.activeTextEditor?.document.uri.fsPath;
  const project = (from ? tools.store.projectOf(from) : undefined) ?? (await pickProject(tools));
  if (!project) {
    return undefined;
  }
  let kinds: CatalogKind[];
  try {
    kinds = (await tools.cli.catalog()).generate;
  } catch (error) {
    await showFailure(tools, error);
    return undefined;
  }
  const kind = kindName ? kinds.find((candidate) => candidate.name === kindName) : await pickKind(kinds);
  if (!kind) {
    return undefined;
  }
  const missing = missingPlugins(kind, project.info);
  if (missing.length > 0) {
    const choice = await vscode.window.showWarningMessage(
      t("Spakky: {0} needs {1}, which {2} does not have.", kind.name, missing.map((name) => `spakky-${name}`).join(", "), project.name),
      t(ADD_PLUGIN),
    );
    if (choice !== t(ADD_PLUGIN) || !(await addPlugins(tools, project, missing))) {
      return undefined;
    }
    return generate(tools, kind.name, folder);
  }
  const relative = folder && tools.store.projectOf(folder.fsPath) === project ? path.relative(project.directory, folder.fsPath) : undefined;
  const target = pathArgument(kind.name, relative, project.info.package);
  const plan = await askName(tools, kind, project, target);
  if (!plan) {
    return undefined;
  }
  try {
    const report = await tools.cli.generate({ kind: kind.name, name: plan.name, project: project.directory, path: target }, false);
    const file = fileToOpen(report.files);
    if (file) {
      await vscode.window.showTextDocument(vscode.Uri.file(path.join(report.directory, file)), { preview: false });
    }
    void vscode.window.showInformationMessage(
      report.files.length === 1
        ? t("Spakky: created {0} ({1} file).", report.name, report.files.length)
        : t("Spakky: created {0} ({1} files).", report.name, report.files.length),
    );
    return report;
  } catch (error) {
    await showFailure(tools, error);
    return undefined;
  }
}

// ---------------------------------------------------------------------------
// Application, check, tests, image
// ---------------------------------------------------------------------------

async function withProject(tools: Tools, row: ViewRow | undefined, work: (project: Project) => Promise<void>): Promise<void> {
  const project = await pickProject(tools, row);
  if (!project) {
    return;
  }
  try {
    await work(project);
  } catch (error) {
    await showFailure(tools, error);
  }
}

/** `Spakky: Check Project`: runs `spakky check` and shows its summary where the project is listed. */
export async function check(tools: Tools, row?: ViewRow): Promise<void> {
  const project = await pickProject(tools, row);
  if (!project) {
    return;
  }
  tools.store.checking.add(project.directory);
  tools.store.touch();
  try {
    const report = await vscode.window.withProgress({ location: { viewId: DASHBOARD_VIEW } }, () => tools.cli.check(project.directory));
    tools.store.checks.set(project.directory, report);
    tools.store.checking.delete(project.directory);
    tools.store.touch();
    const summary = `Spakky: ${project.name} — ${checkSummary(report)}`;
    if (report.summary.errors > 0) {
      void vscode.window.showErrorMessage(summary, t(OPEN_PROBLEMS)).then(openProblems);
    } else if (report.summary.warnings > 0) {
      void vscode.window.showWarningMessage(summary, t(OPEN_PROBLEMS)).then(openProblems);
    } else {
      void vscode.window.showInformationMessage(summary);
    }
  } catch (error) {
    tools.store.checking.delete(project.directory);
    tools.store.checks.delete(project.directory);
    tools.store.touch();
    const choice = await showFailure(tools, error, CHECK_AGAIN);
    if (choice === CHECK_AGAIN) {
      await check(tools, row);
    }
  }
}

function openProblems(choice: string | undefined): void {
  if (choice === t(OPEN_PROBLEMS)) {
    void vscode.commands.executeCommand("workbench.actions.view.problems");
  }
}

async function buildImage(tools: Tools, row?: ViewRow): Promise<void> {
  const project = await pickProject(tools, row);
  if (!project) {
    return;
  }
  const fallback = [project.info.name ?? project.name, project.info.version ?? "latest"].join(":");
  const tag = await vscode.window.showInputBox({
    title: t("Spakky: Build Image of {0}", project.name),
    prompt: t("Image tag. Leave empty for {0}.", fallback),
    placeHolder: fallback,
    validateInput: (value) => (isImageTag(value.trim()) ? undefined : t("A tag has letters, digits and . _ - / : only.")),
  });
  if (tag === undefined) {
    return;
  }
  const last = tools.state.get<string>(ENGINE_STATE, ENGINES[0]);
  const engine = await vscode.window.showQuickPick(
    [...ENGINES].sort((left, right) => Number(right === last) - Number(left === last)).map((name) => ({ label: name })),
    { title: t("Spakky: Build Image of {0}", project.name), placeHolder: t("Container engine that builds the image") },
  );
  if (!engine) {
    return;
  }
  await tools.state.update(ENGINE_STATE, engine.label);
  const args = ["image", "--project", project.directory, "--engine", engine.label];
  if (tag.trim()) {
    args.push("--tag", tag.trim());
  }
  await tools.runner.runTask(t("{0}: image", project.name), project, args);
}

// ---------------------------------------------------------------------------
// Endpoints
// ---------------------------------------------------------------------------

function liveUrl(tools: Tools, row?: ViewRow): string | undefined {
  const project = row?.data?.project;
  const url = project ? tools.runner.status(project.directory).url : undefined;
  if (!url) {
    void vscode.window.showInformationMessage(t("Spakky: start the application first; its address is known once it runs."));
  }
  return url;
}

/** Registers every command of the Dashboard, Endpoints and Plugins views and of code generation. */
export function registerCommands(context: vscode.ExtensionContext, tools: Tools, filterEndpoints: (filter: string) => void): void {
  const register = (id: string, handler: (...args: never[]) => unknown) =>
    context.subscriptions.push(vscode.commands.registerCommand(id, handler));

  register("spakky.refreshProjects", () => tools.store.refresh());
  register("spakky.addPlugins", (row?: ViewRow) => chooseAndAddPlugins(tools, row));
  register("spakky.addPlugin", async (row?: ViewRow) => {
    const project = row?.data?.project;
    const plugin = row?.data?.plugin;
    if (project && plugin) {
      await addPlugins(tools, project, [plugin.package.name]);
    } else {
      await chooseAndAddPlugins(tools);
    }
  });
  register("spakky.removePlugin", (row?: ViewRow) => removePlugin(tools, row));

  // The explorer passes the folder, the Dashboard the row of the project.
  register("spakky.generate", (from?: vscode.Uri | ViewRow) =>
    generate(tools, undefined, from instanceof vscode.Uri ? from : projectFolder(from)),
  );
  // One command per kind for the explorer's submenu; the manifest lists them, the catalog describes them.
  const commands = (context.extension.packageJSON as { contributes: { commands: { command: string }[] } }).contributes.commands;
  for (const { command } of commands.filter((item) => item.command.startsWith(GENERATE_PREFIX))) {
    register(command, (folder?: vscode.Uri) =>
      generate(tools, command.slice(GENERATE_PREFIX.length), folder instanceof vscode.Uri ? folder : undefined),
    );
  }

  register("spakky.run", (row?: ViewRow) => withProject(tools, row, (project) => tools.runner.start(project, false)));
  register("spakky.runWatch", (row?: ViewRow) => withProject(tools, row, (project) => tools.runner.start(project, true)));
  register("spakky.debug", (row?: ViewRow) => withProject(tools, row, (project) => tools.runner.debug(project)));
  register("spakky.stop", (row?: ViewRow) => withProject(tools, row, (project) => tools.runner.stop(project.directory)));
  register("spakky.restart", (row?: ViewRow) => withProject(tools, row, (project) => tools.runner.restart(project)));
  register("spakky.check", (row?: ViewRow) => check(tools, row));
  register("spakky.test", (row?: ViewRow) =>
    withProject(tools, row, (project) => tools.runner.runTask(t("{0}: tests", project.name), project, ["test", "--project", project.directory])),
  );
  register("spakky.testWatch", (row?: ViewRow) =>
    withProject(tools, row, (project) =>
      tools.runner.runTask(t("{0}: tests (watch)", project.name), project, ["test", "--project", project.directory, "--watch"]),
    ),
  );
  register("spakky.buildImage", (row?: ViewRow) => buildImage(tools, row).catch((error) => showFailure(tools, error)));

  register("spakky.refreshEndpoints", () => tools.store.refreshRoutes());
  register("spakky.filterEndpoints", () => {
    const input = vscode.window.createInputBox();
    input.title = t("Spakky: Filter Endpoints");
    input.placeholder = t("Method, path, handler or file, such as: get orders");
    input.onDidChangeValue((value) => filterEndpoints(value));
    input.onDidAccept(() => input.hide());
    input.onDidHide(() => input.dispose());
    input.show();
  });
  register("spakky.clearEndpointFilter", () => filterEndpoints(""));
  register("spakky.openRouteInBrowser", async (row?: ViewRow) => {
    const url = liveUrl(tools, row);
    if (url && row?.data?.route) {
      await vscode.env.openExternal(vscode.Uri.parse(urlOf(url, row.data.route)));
    }
  });
  register("spakky.copyRouteCurl", async (row?: ViewRow) => {
    const url = liveUrl(tools, row);
    if (url && row?.data?.route) {
      await vscode.env.clipboard.writeText(curlOf(url, row.data.route));
      vscode.window.setStatusBarMessage(t("Spakky: curl command copied"), 3000);
    }
  });
  register("spakky.copyRoutePath", async (row?: ViewRow) => {
    const route = row?.data?.route;
    if (route?.path) {
      await vscode.env.clipboard.writeText(route.path);
      vscode.window.setStatusBarMessage(t("Spakky: path copied"), 3000);
    }
  });
  register("spakky.openPyproject", async (row?: ViewRow) => {
    const project = row?.data?.project;
    if (project) {
      await vscode.window.showTextDocument(vscode.Uri.file(path.join(project.directory, "pyproject.toml")));
    }
  });
}
