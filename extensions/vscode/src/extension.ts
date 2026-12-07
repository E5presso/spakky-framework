import * as fs from "fs";
import * as vscode from "vscode";
import { LanguageClient, LanguageClientOptions, ServerOptions, State } from "vscode-languageclient/node";
import { FlowPanel } from "./flowPanel";
import { Focus, PodsResult } from "./model";
import { PodItem, PodTree } from "./podTree";
import { findServer, INSTALL_COMMAND, SERVER_NOT_FOUND_MESSAGE, ServerLocation } from "./server";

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

let client: LanguageClient | undefined;
let output: vscode.OutputChannel;
let status: vscode.LanguageStatusItem;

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
    report("Spakky: not installed", `Run "${INSTALL_COMMAND}"`, vscode.LanguageStatusSeverity.Error);
    tree.show(null);
    panel.schedule();
    void vscode.window
      .showErrorMessage(SERVER_NOT_FOUND_MESSAGE, COPY_INSTALL_COMMAND, OPEN_SETTINGS)
      .then((choice) => {
        if (choice === COPY_INSTALL_COMMAND) {
          void vscode.env.clipboard.writeText(INSTALL_COMMAND);
        }
        if (choice === OPEN_SETTINGS) {
          void vscode.commands.executeCommand(
            "workbench.action.openSettings",
            `${CONFIGURATION_SECTION}.${SERVER_SETTING}`,
          );
        }
      });
    return;
  }
  output.appendLine(`Starting "${server.command} ${SERVER_ARGUMENTS.join(" ")}" (found through: ${server.source}).`);
  report("Spakky: starting", server.command, vscode.LanguageStatusSeverity.Information, true);
  const serverOptions: ServerOptions = { command: server.command, args: SERVER_ARGUMENTS };
  const clientOptions: LanguageClientOptions = {
    documentSelector: [PYTHON],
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
      report("Spakky: stopped", "The Spakky output has the reason", vscode.LanguageStatusSeverity.Warning);
      tree.show(null);
      panel.schedule();
    }
  });
  // The server says when it has analyzed the saved files; the views read the new result then.
  started.onNotification(ANALYZED_NOTIFICATION, async (params: { current: boolean }) => {
    tree.show(await readPods());
    panel.analyzed(params.current);
  });
  client = started;
  try {
    await started.start();
  } catch (error) {
    client = undefined;
    output.appendLine(`Could not start "${server.command}": ${String(error)}`);
    report("Spakky: failed to start", server.command, vscode.LanguageStatusSeverity.Error);
    tree.show(null);
    void vscode.window
      .showErrorMessage(`Spakky: could not start "${server.command}". The Spakky output has the details.`, SHOW_OUTPUT)
      .then((choice) => {
        if (choice === SHOW_OUTPUT) {
          output.show();
        }
      });
    return;
  }
  tree.show(await readPods());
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
  output = vscode.window.createOutputChannel(OUTPUT_NAME);
  status = vscode.languages.createLanguageStatusItem("spakky.server", PYTHON);
  status.name = "Spakky";
  status.command = { command: "spakky.restartServer", title: "Restart" };
  const tree = new PodTree();
  const panel = new FlowPanel(context.extensionUri, readFocus);
  const podView = vscode.window.createTreeView("spakky.pods", { treeDataProvider: tree, showCollapseAll: true });
  const restart = () => startServer(context.extensionPath, tree, panel);

  context.subscriptions.push(
    output,
    status,
    podView,
    vscode.commands.registerCommand("spakky.refreshPods", async () => tree.show(await readPods())),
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
      if (event.affectsConfiguration(`${CONFIGURATION_SECTION}.${SERVER_SETTING}`)) {
        void restart();
      }
    }),
  );

  await restart();
  return { podTree: tree, podView };
}

export async function deactivate(): Promise<void> {
  await client?.stop();
}
