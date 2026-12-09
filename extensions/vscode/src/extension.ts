import * as fs from "fs";
import * as vscode from "vscode";
import { LanguageClient, LanguageClientOptions, ServerOptions, State } from "vscode-languageclient/node";
import { Cli } from "./cli";
import { registerCommands, Tools } from "./commands";
import { FlowPanel } from "./flowPanel";
import { CONFIGURATION_SECTION, locateSpakky, SERVER_SETTING } from "./locate";
import { Focus, PodsResult } from "./model";
import { NewProjectPanel, PENDING_STEP_STATE } from "./newProjectPanel";
import { dueStep } from "./nextStep";
import { openPlace } from "./places";
import { chooseLanguage, language, setLanguage, t } from "./text";
import { iconOf, kindOf } from "./podGroups";
import { PodItem, PodTree } from "./podTree";
import { ProjectStore } from "./projects";
import { Runner } from "./runner";
import { runningApps } from "./runState";
import { INSTALL_COMMAND, SERVER_EXECUTABLE, SERVER_NOT_FOUND_MESSAGE } from "./server";
import { RowTree } from "./tree";
import { dashboardRows, endpointRows, pluginRows, RowData, ViewRow } from "./views";

const SERVER_ARGUMENTS = ["serve"];
const OUTPUT_NAME = "Spakky";
const COPY_INSTALL_COMMAND = "Copy Install Command";
const OPEN_SETTINGS = "Open Settings";
const SHOW_OUTPUT = "Show Output";
const PODS_REQUEST = "spakky/pods";
const FOCUS_REQUEST = "spakky/eventflow/focus";
const ANALYZED_NOTIFICATION = "spakky/analyzed";
const PYTHON = { language: "python", scheme: "file" };
/** Setting that says where the pod a constructor parameter receives is written. */
const INJECTIONS_SETTING = "injections.display";
/** Environment variable the extension's tests set to see another language than the editor's. */
const LANGUAGE_OVERRIDE_VARIABLE = "SPAKKY_LANGUAGE";
const INLAY_HINT = "inlayHint";
const CODE_LENS = "codeLens";
const BOTH = "both";
/** `source` of the diagnostics the server publishes. */
const DIAGNOSTIC_SOURCE = "spakky";
/** Context key the title of the Pods view reads to offer "show" or "hide" for test pods. */
const TEST_PODS_CONTEXT = "spakky.testPodsShown";
/** Workspace state: whether the Pods view lists the pods of tests and examples. */
const TEST_PODS_STATE = "spakky.testPodsShown";
/** Global state: the notice about `editor.codeLens` being off was answered. */
const CODE_LENS_NOTICE_STATE = "spakky.codeLensNoticeAnswered";
const WALKTHROUGH = "spakky.spakky#spakky.gettingStarted";
const FOCUS_PODS_COMMAND = "spakky.pods.focus";
const STATUS_PRIORITY = 100;
const APP_STATUS_PRIORITY = 99;
const DASHBOARD_VIEW = "spakky.dashboard";
const ENDPOINTS_VIEW = "spakky.endpoints";
const PLUGINS_VIEW = "spakky.plugins";
const FOCUS_DASHBOARD_COMMAND = "spakky.dashboard.focus";
const FOCUS_PLUGINS_COMMAND = "spakky.plugins.focus";

/** Whether two paths name the same place; a path that does not exist is compared as it is written. */
function samePath(left: string, right: string): boolean {
  const real = (file: string) => (fs.existsSync(file) ? fs.realpathSync(file) : file);
  return real(left) === real(right);
}
/** Context key the title of the Endpoints view reads to offer "filter" or "clear filter". */
const ENDPOINT_FILTER_CONTEXT = "spakky.endpointsFiltered";
const ENABLE_FOR_PYTHON = "Enable for Python";
const DO_NOT_SHOW_AGAIN = "Don't Show Again";

let client: LanguageClient | undefined;
/** Notification that tells the server where the applications the Dashboard started listen. */
const RUNNING_APPS_NOTIFICATION = "spakky/runningApps";

/** Set once the runner exists: tells a server that (re)started which applications run. */
let announceToServer: () => void = () => undefined;

/** Tells the language server which applications run, for the live part of its hovers. */
function announceRunningApps(runner: Runner): void {
  if (client?.state !== State.Running) {
    return;
  }
  const params = runningApps(runner.statusEntries(), (directory) => vscode.Uri.file(directory).toString());
  void client.sendNotification(RUNNING_APPS_NOTIFICATION, params);
}
let output: vscode.OutputChannel;
let status: vscode.LanguageStatusItem;
let summary: vscode.StatusBarItem;
let podView: vscode.TreeView<PodItem>;

function podCount(count: number): string {
  return count === 1 ? t("{0} pod", count) : t("{0} pods", count);
}

/** Shows the answer to `spakky/pods` in the Pods view and counts it in the status bar. */
function showPods(tree: PodTree, result: PodsResult | null): void {
  tree.show(result);
  summarize(tree);
}

/** Writes how many pods and problems the workspace has into the status bar and the view's title. */
function summarize(tree: PodTree): void {
  const hidden = tree.hiddenTests;
  podView.description = hidden > 0 ? t("{0} in tests hidden", hidden) : undefined;
  const pods = tree.pods.filter((pod) => !pod.test).length;
  if (tree.pods.length === 0) {
    summary.hide();
    return;
  }
  const problems = vscode.languages
    .getDiagnostics()
    .flatMap(([, diagnostics]) => diagnostics)
    .filter(
      (diagnostic) =>
        diagnostic.source === DIAGNOSTIC_SOURCE && diagnostic.severity <= vscode.DiagnosticSeverity.Warning,
    ).length;
  summary.text =
    problems > 0 ? `$(symbol-class) ${podCount(pods)} $(warning) ${problems}` : `$(symbol-class) ${podCount(pods)}`;
  const tooltip = new vscode.MarkdownString(
    [
      `**Spakky** — ${t("{0} pods, {1} errors and warnings about injection or events", pods, problems)}`,
      [
        `[${t("Find Pod")}](command:spakky.findPod)`,
        `[${t("Show Event Flow")}](command:spakky.showEventFlow)`,
        `[${t("Problems")}](command:workbench.actions.view.problems)`,
        `[${t("Get Started")}](command:spakky.openWalkthrough)`,
      ].join(" · "),
      t("Click to open the Pods view."),
    ].join("\n\n"),
  );
  tooltip.isTrusted = {
    enabledCommands: [
      "spakky.findPod",
      "spakky.showEventFlow",
      "workbench.actions.view.problems",
      "spakky.openWalkthrough",
    ],
  };
  summary.tooltip = tooltip;
  summary.show();
}

/** Lets the user pick a pod by name and opens its declaration. */
async function findPod(tree: PodTree): Promise<void> {
  const root = tree.root;
  if (!root || tree.pods.length === 0) {
    void vscode.window.showInformationMessage(t("Spakky: no pods found in this workspace yet."));
    return;
  }
  const items = [...tree.pods]
    .sort((left, right) => Number(left.test) - Number(right.test) || left.name.localeCompare(right.name))
    .map((pod) => ({
      label: `$(${iconOf(pod)}) ${pod.name}`,
      description: [t(kindOf(pod).label), pod.service, pod.primary ? "primary" : "", pod.test ? t("test") : ""]
        .filter(Boolean)
        .join(" · "),
      detail: `${pod.place.path}:${pod.place.line}`,
      pod,
    }));
  const picked = await vscode.window.showQuickPick(items, {
    title: t("Spakky: Find Pod"),
    placeHolder: t("Name of a pod, its kind, or its service"),
    matchOnDescription: true,
    matchOnDetail: true,
  });
  if (picked) {
    await openPlace(root, picked.pod.place);
  }
}

/**
 * Tells once that the lines above pods and event handlers need `editor.codeLens`.
 *
 * The lenses say where a pod is injected and where an event goes; with the editor
 * setting off, the editor draws none of them and says nothing about it.
 */
async function noticeCodeLensOff(context: vscode.ExtensionContext): Promise<void> {
  const editor = vscode.workspace.getConfiguration("editor", { languageId: PYTHON.language });
  if (editor.get<boolean>("codeLens") !== false || context.globalState.get<boolean>(CODE_LENS_NOTICE_STATE)) {
    return;
  }
  const choice = await vscode.window.showInformationMessage(
    t(
      'Spakky writes where a pod is injected and which handlers receive an event above the line as CodeLens, and the setting "editor.codeLens" is off.',
    ),
    t(ENABLE_FOR_PYTHON),
    t(DO_NOT_SHOW_AGAIN),
  );
  if (choice === t(ENABLE_FOR_PYTHON)) {
    await editor.update("codeLens", true, vscode.ConfigurationTarget.Global, true);
  }
  if (choice !== undefined) {
    await context.globalState.update(CODE_LENS_NOTICE_STATE, true);
  }
}

/** Shows the server's state in the language status of Python files, next to the language name. */
function report(text: string, detail: string, severity: vscode.LanguageStatusSeverity, busy = false): void {
  status.text = text;
  status.detail = detail;
  status.severity = severity;
  status.busy = busy;
}

async function readPods(): Promise<PodsResult | null> {
  if (!client?.isRunning()) {
    return null;
  }
  try {
    return await client.sendRequest<PodsResult | null>(PODS_REQUEST, {});
  } catch (error) {
    output.appendLine(`Could not read the pods: ${String(error)}`);
    return null;
  }
}

async function readFocus(uri: vscode.Uri, line: number): Promise<Focus | null | undefined> {
  if (!client?.isRunning()) {
    return undefined;
  }
  try {
    return await client.sendRequest<Focus | null>(FOCUS_REQUEST, { uri: uri.toString(), line });
  } catch (error) {
    output.appendLine(`Could not read the event flow: ${String(error)}`);
    return undefined;
  }
}

/** Stops the running server, if any, and starts the one `locateServer` finds now. */
async function startServer(extensionPath: string, tree: PodTree, panel: FlowPanel, analyzed: () => void): Promise<void> {
  const previous = client;
  client = undefined;
  if (previous) {
    try {
      await previous.stop();
    } catch (error) {
      output.appendLine(`The previous server did not stop cleanly: ${String(error)}`);
    }
  }
  const server = locateSpakky(extensionPath);
  if (!server) {
    output.appendLine(SERVER_NOT_FOUND_MESSAGE);
    report(t("Spakky: not installed"), t('Run "{0}"', INSTALL_COMMAND), vscode.LanguageStatusSeverity.Error);
    showPods(tree, null);
    panel.schedule();
    void vscode.window
      .showErrorMessage(
        t(
          'Spakky: the {0} executable was not found. Run "{1}" in this project, then run "Spakky: Restart Server".',
          SERVER_EXECUTABLE,
          INSTALL_COMMAND,
        ),
        t(COPY_INSTALL_COMMAND),
        t(OPEN_SETTINGS),
      )
      .then((choice) => {
        if (choice === t(COPY_INSTALL_COMMAND)) {
          void vscode.env.clipboard.writeText(INSTALL_COMMAND);
        }
        if (choice === t(OPEN_SETTINGS)) {
          void vscode.commands.executeCommand(
            "workbench.action.openSettings",
            `${CONFIGURATION_SECTION}.${SERVER_SETTING}`,
          );
        }
      });
    return;
  }
  output.appendLine(`Starting "${server.command} ${SERVER_ARGUMENTS.join(" ")}" (found through: ${server.source}).`);
  report(t("Spakky: starting"), server.command, vscode.LanguageStatusSeverity.Information, true);
  const serverOptions: ServerOptions = { command: server.command, args: SERVER_ARGUMENTS };
  const display = vscode.workspace.getConfiguration(CONFIGURATION_SECTION).get<string>(INJECTIONS_SETTING, INLAY_HINT);
  const clientOptions: LanguageClientOptions = {
    documentSelector: [PYTHON],
    initializationOptions: {
      language: language(),
      parameterHints: display === INLAY_HINT || display === BOTH,
      parameterLenses: display === CODE_LENS || display === BOTH,
    },
    workspaceFolder: vscode.workspace.workspaceFolders?.[0],
    outputChannel: output,
  };
  const started = new LanguageClient("spakky", OUTPUT_NAME, serverOptions, clientOptions);
  // The client restarts a crashed server itself and says so when it gives up; the views follow its state.
  started.onDidChangeState((event) => {
    if (client !== started) {
      return;
    }
    if (event.newState === State.Running) {
      // A server the client restarted after a crash knows of no application.
      announceToServer();
      report("Spakky", `${server.command} (${server.source})`, vscode.LanguageStatusSeverity.Information);
    }
    if (event.newState === State.Stopped) {
      report(t("Spakky: stopped"), t("The Spakky output has the reason"), vscode.LanguageStatusSeverity.Warning);
      showPods(tree, null);
      panel.schedule();
    }
  });
  // The server says when it has analyzed the saved files; the views read the new result then.
  started.onNotification(ANALYZED_NOTIFICATION, async (params: { current: boolean }) => {
    showPods(tree, await readPods());
    panel.analyzed(params.current);
    analyzed();
  });
  client = started;
  try {
    await started.start();
  } catch (error) {
    client = undefined;
    output.appendLine(`Could not start "${server.command}": ${String(error)}`);
    report(t("Spakky: failed to start"), server.command, vscode.LanguageStatusSeverity.Error);
    showPods(tree, null);
    void vscode.window
      .showErrorMessage(
        t('Spakky: could not start "{0}". The Spakky output has the details.', server.command),
        t(SHOW_OUTPUT),
      )
      .then((choice) => {
        if (choice === t(SHOW_OUTPUT)) {
          output.show();
        }
      });
    return;
  }
  showPods(tree, await readPods());
  panel.schedule();
}

/** Shows several places as the editor shows references: a peek list at the line they belong to. */
async function showLocations(uri: vscode.Uri, position: vscode.Position, targets: vscode.Location[]): Promise<void> {
  if (targets.length === 1) {
    await vscode.window.showTextDocument(targets[0].uri, { selection: targets[0].range });
  } else if (targets.length > 1) {
    await vscode.commands.executeCommand("editor.action.showReferences", uri, position, targets);
  }
}

/** What `activate` returns; the extension's own tests use it to drive the pod view. */
export interface SpakkyExtension {
  podTree: PodTree;
  podView: vscode.TreeView<PodItem>;
  /** The projects of the workspace, as the `spakky` command describes them. */
  projects: ProjectStore;
  runner: Runner;
  dashboard: RowTree<RowData>;
  dashboardView: vscode.TreeView<ViewRow>;
  endpoints: RowTree<RowData>;
  endpointView: vscode.TreeView<ViewRow>;
  plugins: RowTree<RowData>;
  pluginView: vscode.TreeView<ViewRow>;
  newProject: NewProjectPanel;
  /** Shows only the entry points that have the words of `filter`. */
  filterEndpoints(filter: string): void;
}

/** Shows in the status bar which applications run; a click opens the Dashboard. */
function showApplications(item: vscode.StatusBarItem, store: ProjectStore, runner: Runner): void {
  const active = runner.active();
  if (active.length === 0) {
    item.hide();
    return;
  }
  const lines = active.map((directory) => {
    const status = runner.status(directory);
    const name = store.projects.find((project) => project.directory === directory)?.name ?? directory;
    return { name, status };
  });
  const starting = lines.some((line) => line.status.state === "starting");
  const failed = lines.some((line) => line.status.state === "failed");
  const icon = failed ? "error" : starting ? "loading~spin" : "circle-filled";
  item.text = `$(${icon}) ${lines.map((line) => line.name).join(", ")}`;
  item.backgroundColor = failed ? new vscode.ThemeColor("statusBarItem.errorBackground") : undefined;
  item.tooltip = lines
    .map((line) => {
      const state =
        line.status.state === "failed"
          ? t("Failed")
          : line.status.state === "starting"
            ? t("Starting")
            : t("Running");
      return [line.name, state, line.status.url].filter(Boolean).join(" · ");
    })
    .concat(t("Click to open the Dashboard."))
    .join("\n");
  item.show();
}

export async function activate(context: vscode.ExtensionContext): Promise<SpakkyExtension> {
  // The words below are written before the server starts, so the language is chosen first.
  setLanguage(chooseLanguage(vscode.env.language, process.env[LANGUAGE_OVERRIDE_VARIABLE]));
  output = vscode.window.createOutputChannel(OUTPUT_NAME);
  status = vscode.languages.createLanguageStatusItem("spakky.server", PYTHON);
  status.name = "Spakky";
  status.command = { command: "spakky.restartServer", title: t("Restart") };
  const tree = new PodTree();
  const panel = new FlowPanel(context.extensionUri, readFocus);
  podView = vscode.window.createTreeView("spakky.pods", { treeDataProvider: tree, showCollapseAll: true });
  summary = vscode.window.createStatusBarItem("spakky.summary", vscode.StatusBarAlignment.Left, STATUS_PRIORITY);
  summary.name = "Spakky";
  summary.command = FOCUS_PODS_COMMAND;

  const cli = new Cli(
    () => locateSpakky(context.extensionPath)?.command,
    (line) => output.appendLine(line),
  );
  const store = new ProjectStore(cli);
  const runner = new Runner(cli);
  announceToServer = () => announceRunningApps(runner);
  const newProject = new NewProjectPanel(context, cli, output);
  const dashboard = new RowTree<RowData>();
  const endpoints = new RowTree<RowData>();
  const plugins = new RowTree<RowData>();
  const dashboardView = vscode.window.createTreeView(DASHBOARD_VIEW, { treeDataProvider: dashboard });
  const endpointView = vscode.window.createTreeView(ENDPOINTS_VIEW, { treeDataProvider: endpoints, showCollapseAll: true });
  const pluginView = vscode.window.createTreeView(PLUGINS_VIEW, { treeDataProvider: plugins, showCollapseAll: true });
  const applications = vscode.window.createStatusBarItem("spakky.applications", vscode.StatusBarAlignment.Left, APP_STATUS_PRIORITY);
  applications.name = t("Spakky Applications");
  applications.command = FOCUS_DASHBOARD_COMMAND;
  let endpointFilter = "";
  const draw = () => {
    for (const kind of store.catalog?.run ?? []) {
      if (kind.port !== undefined) {
        runner.catalogPorts.set(kind.kind, kind.port);
      }
    }
    dashboard.show(dashboardRows(store.projects, (directory) => runner.status(directory), store.checks, store.checking));
    endpoints.show(
      endpointRows(store.projects, endpointFilter, (directory) => runner.status(directory).state === "running"),
    );
    plugins.show(store.catalog ? pluginRows(store.projects, store.catalog) : []);
    endpointView.description = endpointFilter ? t("filter: {0}", endpointFilter) : undefined;
    // A file that does not parse: the command's own words say which, above the routes that were read before.
    endpointView.message = store.projects.find((project) => project.routesError)?.routesError;
    showApplications(applications, store, runner);
  };
  const filterEndpoints = (filter: string) => {
    endpointFilter = filter.trim();
    void vscode.commands.executeCommand("setContext", ENDPOINT_FILTER_CONTEXT, endpointFilter !== "");
    draw();
  };
  const tools: Tools = { cli, store, runner, output, state: context.globalState };
  registerCommands(context, tools, filterEndpoints);
  // A step of the page of a created project: done once the project is one the Dashboard lists.
  newProject.doStep = async (step) => {
    const project = store.projects.find((candidate) => samePath(candidate.directory, step.directory));
    if (!project) {
      return false;
    }
    if (step.step === "plugins") {
      await vscode.commands.executeCommand(FOCUS_PLUGINS_COMMAND);
    } else if (step.step === "generate") {
      await vscode.commands.executeCommand("spakky.generate", vscode.Uri.file(project.directory));
    } else {
      await vscode.commands.executeCommand(FOCUS_DASHBOARD_COMMAND);
      await vscode.commands.executeCommand("spakky.run", { data: { project } });
    }
    return true;
  };
  const doPendingStep = async () => {
    const stored = context.globalState.get<unknown>(PENDING_STEP_STATE);
    const directory = (stored as { directory?: unknown } | undefined)?.directory;
    // The folder may be open under another name of the same place (`/tmp` and `/private/tmp`).
    const open =
      typeof directory === "string"
        ? (vscode.workspace.workspaceFolders ?? []).filter((folder) => samePath(folder.uri.fsPath, directory)).map(() => directory)
        : [];
    const due = dueStep(stored, open, Date.now());
    if (due && store.state === "some" && store.projects.some((project) => samePath(project.directory, due.directory))) {
      await context.globalState.update(PENDING_STEP_STATE, undefined);
      await newProject.doStep(due);
    }
  };
  const restart = async () => {
    // Another executable may answer from now on, with another catalog.
    cli.reset();
    await startServer(context.extensionPath, tree, panel, () => void store.refreshRoutes());
    // A new server knows of no application until it is told.
    announceRunningApps(runner);
    await store.refresh();
  };
  const showTestPods = async (shown: boolean) => {
    tree.showTests(shown);
    summarize(tree);
    await context.workspaceState.update(TEST_PODS_STATE, shown);
    await vscode.commands.executeCommand("setContext", TEST_PODS_CONTEXT, shown);
  };
  await showTestPods(context.workspaceState.get<boolean>(TEST_PODS_STATE, false));

  context.subscriptions.push(
    output,
    status,
    summary,
    podView,
    store,
    runner,
    newProject,
    dashboardView,
    endpointView,
    pluginView,
    applications,
    store.onDidChange(draw),
    store.onDidChange(() => void doPendingStep()),
    runner.onDidChange(draw),
    runner.onDidChange(() => announceRunningApps(runner)),
    vscode.commands.registerCommand("spakky.newProject", () => newProject.show()),
    vscode.commands.registerCommand("spakky.refreshPods", async () => showPods(tree, await readPods())),
    vscode.commands.registerCommand("spakky.findPod", () => findPod(tree)),
    vscode.commands.registerCommand("spakky.showTestPods", () => showTestPods(true)),
    vscode.commands.registerCommand("spakky.hideTestPods", () => showTestPods(false)),
    vscode.commands.registerCommand("spakky.openWalkthrough", () =>
      vscode.commands.executeCommand("workbench.action.openWalkthrough", WALKTHROUGH, false),
    ),
    // Diagnostics arrive after the pods of an analysis; the count in the status bar follows them.
    vscode.languages.onDidChangeDiagnostics(() => summarize(tree)),
    vscode.commands.registerCommand("spakky.restartServer", restart),
    vscode.commands.registerCommand("spakky.showOutput", () => output.show()),
    vscode.commands.registerCommand("spakky.showInjections", async (item?: PodItem) => {
      if (item?.location) {
        await showLocations(item.location.uri, item.location.range.start, item.injections);
      }
    }),
    // The "Show event flow" lens passes the document and the 0-based line of its method.
    vscode.commands.registerCommand("spakky.showEventFlow", async (uri?: string, line?: number) => {
      if (uri !== undefined && line !== undefined) {
        const position = new vscode.Position(line, 0);
        await vscode.window.showTextDocument(vscode.Uri.parse(uri), {
          selection: new vscode.Range(position, position),
        });
      }
      await panel.show();
    }),
    // A lens of the server passes the document, the 0-based line, and where the lens leads.
    vscode.commands.registerCommand(
      "spakky.showLocations",
      (uri: string, line: number, locations: { uri: string; range: vscode.Range }[]) =>
        showLocations(
          vscode.Uri.parse(uri),
          new vscode.Position(line, 0),
          locations.map(
            (location) =>
              new vscode.Location(
                vscode.Uri.parse(location.uri),
                new vscode.Position(location.range.start.line, location.range.start.character),
              ),
          ),
        ),
    ),
    vscode.window.onDidChangeTextEditorSelection(() => panel.schedule()),
    vscode.window.onDidChangeActiveTextEditor(() => panel.schedule()),
    vscode.workspace.onDidChangeConfiguration((event) => {
      if (
        event.affectsConfiguration(`${CONFIGURATION_SECTION}.${SERVER_SETTING}`) ||
        event.affectsConfiguration(`${CONFIGURATION_SECTION}.${INJECTIONS_SETTING}`)
      ) {
        void restart();
      }
    }),
  );

  await restart();
  void noticeCodeLensOff(context);
  return {
    podTree: tree,
    podView,
    projects: store,
    runner,
    dashboard,
    dashboardView,
    endpoints,
    endpointView,
    plugins,
    pluginView,
    newProject,
    filterEndpoints,
  };
}

export async function deactivate(): Promise<void> {
  await client?.stop();
}
