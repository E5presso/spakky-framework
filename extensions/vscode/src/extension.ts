import * as fs from "fs";
import * as vscode from "vscode";
import { LanguageClient, LanguageClientOptions, ServerOptions, State } from "vscode-languageclient/node";
import { FlowPanel } from "./flowPanel";
import { Focus, PodsResult } from "./model";
import { openPlace } from "./places";
import { chooseLanguage, language, setLanguage, t } from "./text";
import { iconOf, kindOf } from "./podGroups";
import { PodItem, PodTree } from "./podTree";
import { findServer, INSTALL_COMMAND, SERVER_EXECUTABLE, SERVER_NOT_FOUND_MESSAGE, ServerLocation } from "./server";

const SERVER_ARGUMENTS = ["serve"];
const CONFIGURATION_SECTION = "spakky";
const SERVER_SETTING = "languageServer.command";
const OUTPUT_NAME = "Spakky";
const COPY_INSTALL_COMMAND = "Copy Install Command";
const OPEN_SETTINGS = "Open Settings";
const SHOW_OUTPUT = "Show Output";
const SERVER_OVERRIDE_VARIABLE = "SPAKKY_LANGUAGE_SERVER";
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
const ENABLE_FOR_PYTHON = "Enable for Python";
const DO_NOT_SHOW_AGAIN = "Don't Show Again";

let client: LanguageClient | undefined;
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

/** Finds the server with what this editor window knows; the order is in `findServer`. */
function locateServer(extensionPath: string): ServerLocation | undefined {
  return findServer({
    override: process.env[SERVER_OVERRIDE_VARIABLE],
    configured: vscode.workspace.getConfiguration(CONFIGURATION_SECTION).get<string>(SERVER_SETTING),
    workspaceFolders: (vscode.workspace.workspaceFolders ?? []).map((folder) => folder.uri.fsPath),
    extensionPath,
    platform: process.platform,
    searchPath: process.env.PATH,
    exists: fs.existsSync,
  });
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
async function startServer(extensionPath: string, tree: PodTree, panel: FlowPanel): Promise<void> {
  const previous = client;
  client = undefined;
  if (previous) {
    try {
      await previous.stop();
    } catch (error) {
      output.appendLine(`The previous server did not stop cleanly: ${String(error)}`);
    }
  }
  const server = locateServer(extensionPath);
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
  const restart = () => startServer(context.extensionPath, tree, panel);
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
  return { podTree: tree, podView };
}

export async function deactivate(): Promise<void> {
  await client?.stop();
}
