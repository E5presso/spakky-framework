import * as fs from "fs";
import * as path from "path";
import * as vscode from "vscode";
import { LanguageClient, LanguageClientOptions, ServerOptions } from "vscode-languageclient/node";

const SERVER_EXECUTABLE = "spakky-language-server";
const SERVER_OVERRIDE_VARIABLE = "SPAKKY_LANGUAGE_SERVER";
const PODS_REQUEST = "spakky/pods";
const FOCUS_REQUEST = "spakky/eventflow/focus";
const FOCUS_DELAY_MS = 150;

interface Place {
  path: string;
  line: number;
}

interface PodReference {
  id: string;
  name: string;
  place: Place;
}

interface PodDependency {
  name: string;
  type: string;
  state: string;
  place: Place;
  pods: PodReference[];
}

interface PodUse extends PodReference {
  parameter: string;
}

interface Pod extends PodReference {
  stereotype: string;
  service: string;
  primary: boolean;
  dependencies: PodDependency[];
  injectedInto: PodUse[];
}

interface PodsResult {
  root: string;
  pods: Pod[];
}

interface FlowNode {
  kind: string;
  service: string;
  name: string;
  receives: string | null;
  emits: string[];
  place: Place;
}

interface Focus {
  root: string;
  node: FlowNode;
  before: FlowNode[][];
  after: FlowNode[][];
  rollback: { event: string; handlers: FlowNode[] }[];
  cycles: string[];
}

let client: LanguageClient | undefined;

/** Finds the server: the test override, the setting, the workspace's .venv, then PATH. */
function serverCommand(folder: vscode.WorkspaceFolder | undefined): string {
  const override = process.env[SERVER_OVERRIDE_VARIABLE];
  if (override) {
    return override;
  }
  const configured = vscode.workspace.getConfiguration("spakky").get<string>("languageServer.command");
  if (configured) {
    return configured;
  }
  if (folder) {
    const scripts = process.platform === "win32" ? "Scripts" : "bin";
    const suffix = process.platform === "win32" ? ".exe" : "";
    const local = path.join(folder.uri.fsPath, ".venv", scripts, SERVER_EXECUTABLE + suffix);
    if (fs.existsSync(local)) {
      return local;
    }
  }
  return SERVER_EXECUTABLE;
}

function placeUri(root: string, place: Place): vscode.Uri {
  return vscode.Uri.parse(root).with({ path: `${vscode.Uri.parse(root).path}/${place.path}` });
}

async function openPlace(root: string, place: Place): Promise<void> {
  const position = new vscode.Position(place.line - 1, 0);
  await vscode.window.showTextDocument(placeUri(root, place), {
    selection: new vscode.Range(position, position),
    preview: true,
  });
}

/** One row of the pod tree: a service, a pod, a group under a pod, or a leaf that opens a line. */
class PodItem extends vscode.TreeItem {
  constructor(
    label: string,
    readonly children: PodItem[],
    options: { description?: string; icon?: string; root?: string; place?: Place; tooltip?: string } = {},
  ) {
    super(
      label,
      children.length > 0 ? vscode.TreeItemCollapsibleState.Collapsed : vscode.TreeItemCollapsibleState.None,
    );
    this.description = options.description;
    this.tooltip = options.tooltip;
    if (options.icon) {
      this.iconPath = new vscode.ThemeIcon(options.icon);
    }
    if (options.root && options.place) {
      this.command = { command: "spakky.openPlace", title: "Open", arguments: [options.root, options.place] };
    }
  }
}

const STATE_ICONS: Record<string, string> = {
  resolved: "arrow-right",
  collection: "list-unordered",
  qualified: "filter",
  ambiguous: "error",
  missing: "warning",
  external: "package",
};

class PodTree implements vscode.TreeDataProvider<PodItem> {
  private readonly changed = new vscode.EventEmitter<void>();
  readonly onDidChangeTreeData = this.changed.event;
  private roots: PodItem[] = [];

  async refresh(): Promise<void> {
    const result = client ? await client.sendRequest<PodsResult | null>(PODS_REQUEST, {}) : null;
    this.roots = result ? this.build(result) : [];
    this.changed.fire();
  }

  getTreeItem(item: PodItem): vscode.TreeItem {
    return item;
  }

  getChildren(item?: PodItem): PodItem[] {
    return item ? item.children : this.roots;
  }

  private build(result: PodsResult): PodItem[] {
    const services = new Map<string, Pod[]>();
    for (const pod of result.pods) {
      services.set(pod.service, [...(services.get(pod.service) ?? []), pod]);
    }
    return [...services.entries()]
      .sort(([left], [right]) => left.localeCompare(right))
      .map(([service, pods]) => {
        const item = new PodItem(
          service,
          pods.map((pod) => this.pod(result.root, pod)),
          { description: `${pods.length} pods`, icon: "server" },
        );
        item.collapsibleState = vscode.TreeItemCollapsibleState.Expanded;
        return item;
      });
  }

  private pod(root: string, pod: Pod): PodItem {
    const needs = pod.dependencies.map(
      (dependency) =>
        new PodItem(
          dependency.name,
          dependency.pods.length > 1
            ? dependency.pods.map(
                (candidate) => new PodItem(candidate.name, [], { icon: "symbol-class", root, place: candidate.place }),
              )
            : [],
          {
            description:
              dependency.pods.length === 1
                ? dependency.pods[0].name
                : `${dependency.type} (${dependency.state}${dependency.pods.length ? `, ${dependency.pods.length} pods` : ""})`,
            icon: STATE_ICONS[dependency.state],
            root,
            place: dependency.pods.length === 1 ? dependency.pods[0].place : dependency.place,
            tooltip: `${dependency.name}: ${dependency.type} — ${dependency.state}`,
          },
        ),
    );
    const users = pod.injectedInto.map(
      (use) => new PodItem(use.name, [], { description: use.parameter, icon: "arrow-left", root, place: use.place }),
    );
    const groups: PodItem[] = [];
    if (needs.length > 0) {
      groups.push(new PodItem("receives", needs, { description: `${needs.length}`, icon: "arrow-down" }));
    }
    if (users.length > 0) {
      groups.push(new PodItem("injected into", users, { description: `${users.length}`, icon: "arrow-up" }));
    }
    return new PodItem(pod.name, groups, {
      description: pod.primary ? `${pod.stereotype} · primary` : pod.stereotype,
      icon: "symbol-class",
      root,
      place: pod.place,
    });
  }
}

/** The panel that shows the flow before and after the handler under the cursor. */
class FlowPanel {
  private panel: vscode.WebviewPanel | undefined;
  private timer: NodeJS.Timeout | undefined;
  private shown = "";

  async show(): Promise<void> {
    if (!this.panel) {
      this.panel = vscode.window.createWebviewPanel(
        "spakky.eventFlow",
        "Spakky Event Flow",
        { viewColumn: vscode.ViewColumn.Beside, preserveFocus: true },
        { enableScripts: true },
      );
      this.panel.onDidDispose(() => {
        this.panel = undefined;
        this.shown = "";
      });
      this.panel.webview.onDidReceiveMessage((message: { root: string; place: Place }) =>
        openPlace(message.root, message.place),
      );
    }
    await this.update();
  }

  schedule(): void {
    if (!this.panel) {
      return;
    }
    clearTimeout(this.timer);
    this.timer = setTimeout(() => void this.update(), FOCUS_DELAY_MS);
  }

  private async update(): Promise<void> {
    const editor = vscode.window.activeTextEditor;
    if (!this.panel || !client || !editor || editor.document.languageId !== "python") {
      return;
    }
    const focus = await client.sendRequest<Focus | null>(FOCUS_REQUEST, {
      uri: editor.document.uri.toString(),
      line: editor.selection.active.line,
    });
    const html = focus ? renderFocus(focus) : renderEmpty();
    if (html !== this.shown) {
      this.shown = html;
      this.panel.webview.html = html;
    }
  }
}

function escapeHtml(text: string): string {
  return text.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c] ?? c);
}

function nodeCard(root: string, node: FlowNode, current = false): string {
  const data = escapeHtml(JSON.stringify({ root, place: node.place }));
  const receives = node.receives ? `<div class="event in">${escapeHtml(node.receives)} →</div>` : "";
  const emits = node.emits.map((event) => `<div class="event out">→ ${escapeHtml(event)}</div>`).join("");
  return `<button class="card${current ? " current" : ""}" data-open="${data}">
    ${receives}
    <div class="service">${escapeHtml(node.service)}</div>
    <div class="name">${escapeHtml(node.name)}</div>
    ${emits}
  </button>`;
}

function column(title: string, root: string, nodes: FlowNode[]): string {
  return `<div class="column"><div class="title">${escapeHtml(title)}</div>${nodes
    .map((node) => nodeCard(root, node))
    .join("")}</div>`;
}

const PANEL_STYLE = `
  body { font-family: var(--vscode-font-family); font-size: var(--vscode-font-size); color: var(--vscode-foreground); padding: 12px; }
  h2 { font-size: 12px; text-transform: uppercase; letter-spacing: .06em; color: var(--vscode-descriptionForeground); margin: 18px 0 8px; }
  .flow { display: flex; gap: 14px; overflow-x: auto; align-items: flex-start; padding-bottom: 6px; }
  .column { display: flex; flex-direction: column; gap: 8px; min-width: 190px; }
  .title { font-size: 11px; color: var(--vscode-descriptionForeground); }
  .card { text-align: left; font: inherit; color: inherit; cursor: pointer; padding: 7px 9px; border-radius: 5px;
          background: var(--vscode-editorWidget-background); border: 1px solid var(--vscode-editorWidget-border, transparent); }
  .card:hover { border-color: var(--vscode-focusBorder); }
  .card.current { border-color: var(--vscode-focusBorder); border-width: 2px; }
  .service { font-size: 11px; color: var(--vscode-descriptionForeground); }
  .name { font-weight: 600; }
  .event { font-size: 11px; font-family: var(--vscode-editor-font-family); color: var(--vscode-textLink-foreground); }
  .cycle { color: var(--vscode-errorForeground); margin: 4px 0; }
  ol { padding-left: 20px; margin: 0; }
  li { margin: 6px 0; }
  .none { color: var(--vscode-descriptionForeground); }
  .fault { font-family: var(--vscode-editor-font-family); }
`;

const PANEL_SCRIPT = `
  const vscode = acquireVsCodeApi();
  for (const card of document.querySelectorAll("[data-open]")) {
    card.addEventListener("click", () => vscode.postMessage(JSON.parse(card.dataset.open)));
  }
`;

function page(body: string): string {
  return `<!DOCTYPE html><html><head><meta charset="utf-8"><style>${PANEL_STYLE}</style></head>
    <body>${body}<script>${PANEL_SCRIPT}</script></body></html>`;
}

function renderEmpty(): string {
  return page(
    `<p class="none">Put the cursor inside an <code>@on_event</code> or <code>@on_fault</code> handler, or inside a use case that publishes an event.</p>`,
  );
}

function renderFocus(focus: Focus): string {
  const before = [...focus.before]
    .reverse()
    .map((hop, index, hops) => column(`${hops.length - index} step${hops.length - index === 1 ? "" : "s"} before`, focus.root, hop));
  const after = focus.after.map((hop, index) => column(`${index + 1} step${index === 0 ? "" : "s"} after`, focus.root, hop));
  const current = `<div class="column"><div class="title">here</div>${nodeCard(focus.root, focus.node, true)}</div>`;
  const cycles = focus.cycles.map((cycle) => `<div class="cycle">Event cycle: ${escapeHtml(cycle)}</div>`).join("");
  const rollback =
    focus.rollback.length === 0
      ? `<p class="none">This method receives no event, so nothing is undone when it fails.</p>`
      : `<ol>${focus.rollback
          .map(
            (step) =>
              `<li><span class="fault">Fault[${escapeHtml(step.event)}]</span> ${
                step.handlers.length === 0
                  ? `<span class="none">— no @on_fault handler: not undone</span>`
                  : `<div class="flow">${step.handlers.map((handler) => nodeCard(focus.root, handler)).join("")}</div>`
              }</li>`,
          )
          .join("")}</ol>`;
  return page(
    `${cycles}<h2>Flow</h2><div class="flow">${before.join("")}${current}${after.join("")}</div>
     <h2>If this fails</h2>${rollback}`,
  );
}

export async function activate(context: vscode.ExtensionContext): Promise<void> {
  const folder = vscode.workspace.workspaceFolders?.[0];
  const serverOptions: ServerOptions = { command: serverCommand(folder), args: [] };
  const clientOptions: LanguageClientOptions = {
    documentSelector: [{ scheme: "file", language: "python" }],
    workspaceFolder: folder,
  };
  client = new LanguageClient("spakky", "Spakky", serverOptions, clientOptions);
  const tree = new PodTree();
  const panel = new FlowPanel();

  context.subscriptions.push(
    vscode.window.registerTreeDataProvider("spakky.pods", tree),
    vscode.commands.registerCommand("spakky.refreshPods", () => tree.refresh()),
    vscode.commands.registerCommand("spakky.showEventFlow", () => panel.show()),
    vscode.commands.registerCommand("spakky.openPlace", (root: string, place: Place) => openPlace(root, place)),
    vscode.commands.registerCommand(
      "spakky.showLocations",
      async (uri: string, line: number, locations: { uri: string; range: vscode.Range }[]) => {
        const targets = locations.map(
          (location) =>
            new vscode.Location(
              vscode.Uri.parse(location.uri),
              new vscode.Range(
                location.range.start.line,
                location.range.start.character,
                location.range.start.line,
                location.range.start.character,
              ),
            ),
        );
        if (targets.length === 0) {
          void vscode.window.showInformationMessage("Spakky: nothing in this workspace to go to.");
          return;
        }
        if (targets.length === 1) {
          await vscode.window.showTextDocument(targets[0].uri, { selection: targets[0].range });
          return;
        }
        await vscode.commands.executeCommand(
          "editor.action.showReferences",
          vscode.Uri.parse(uri),
          new vscode.Position(line, 0),
          targets,
        );
      },
    ),
    vscode.window.onDidChangeTextEditorSelection(() => panel.schedule()),
    vscode.workspace.onDidSaveTextDocument(() => {
      // The server re-analyzes on save; ask again once it has had time to answer.
      setTimeout(() => {
        void tree.refresh();
        panel.schedule();
      }, FOCUS_DELAY_MS);
    }),
  );

  try {
    await client.start();
  } catch (error) {
    void vscode.window.showErrorMessage(
      `Spakky: could not start "${serverOptions.command}". Install spakky-language-server in the workspace's .venv, or set spakky.languageServer.command. (${String(error)})`,
    );
    return;
  }
  await tree.refresh();
}

export async function deactivate(): Promise<void> {
  await client?.stop();
}
