import * as vscode from "vscode";
import { Focus, FlowState, Place } from "./model";
import { openPlace } from "./places";

const VIEW_TYPE = "spakky.eventFlow";
const TITLE = "Event Flow";
const FOCUS_DELAY_MS = 150;
/** Commands the panel's links may run. */
const PANEL_COMMANDS = ["spakky.restartServer", "spakky.showOutput"];

type PanelMessage = { type: "open"; root: string; place: Place } | { type: "command"; command: string };

function nonce(): string {
  const letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789";
  return Array.from({ length: 32 }, () => letters[Math.floor(Math.random() * letters.length)]).join("");
}

/** The panel that shows the event flow before and after the method at the cursor. */
export class FlowPanel {
  private panel: vscode.WebviewPanel | undefined;
  private timer: NodeJS.Timeout | undefined;
  private posted = "";
  private stale = false;
  /** Editor group of the source file the flow was read from; clicked methods open there. */
  private sourceColumn: vscode.ViewColumn | undefined;

  /**
   * `readFocus` asks the server for the flow at a line: undefined when the server
   * is not running, null when no flow starts at that line.
   */
  constructor(
    private readonly extensionUri: vscode.Uri,
    private readonly readFocus: (uri: vscode.Uri, line: number) => Promise<Focus | null | undefined>,
  ) {}

  /** Opens the panel beside the editor without taking the keyboard focus from it. */
  async show(): Promise<void> {
    if (this.panel) {
      this.panel.reveal(undefined, true);
    } else {
      const media = vscode.Uri.joinPath(this.extensionUri, "media");
      const codicons = vscode.Uri.joinPath(this.extensionUri, "node_modules", "@vscode", "codicons", "dist");
      this.panel = vscode.window.createWebviewPanel(
        VIEW_TYPE,
        TITLE,
        { viewColumn: vscode.ViewColumn.Beside, preserveFocus: true },
        { enableScripts: true, localResourceRoots: [media, codicons] },
      );
      this.panel.onDidDispose(() => {
        this.panel = undefined;
        this.posted = "";
      });
      this.panel.webview.onDidReceiveMessage((message: PanelMessage) => {
        if (message.type === "open") {
          void openPlace(message.root, message.place, this.sourceColumn ?? vscode.ViewColumn.One);
        } else if (PANEL_COMMANDS.includes(message.command)) {
          void vscode.commands.executeCommand(message.command);
        }
      });
      this.panel.webview.html = this.shell(this.panel.webview, media, codicons);
    }
    await this.update();
  }

  /** Reads the flow again shortly, once the cursor has stopped moving. */
  schedule(): void {
    if (!this.panel) {
      return;
    }
    clearTimeout(this.timer);
    this.timer = setTimeout(() => void this.update(), FOCUS_DELAY_MS);
  }

  /** Tells the panel whether the server's last analysis covers the files as saved now. */
  analyzed(current: boolean): void {
    this.stale = !current;
    this.schedule();
  }

  private async update(): Promise<void> {
    const editor = vscode.window.activeTextEditor;
    if (!this.panel) {
      return;
    }
    if (!editor || editor.document.languageId !== "python") {
      // The panel itself, or a file of another language, has the focus: keep what is shown.
      if (this.posted === "") {
        this.post({ kind: "empty" });
      }
      return;
    }
    this.sourceColumn = editor.viewColumn;
    const focus = await this.readFocus(editor.document.uri, editor.selection.active.line);
    if (focus === undefined) {
      this.post({ kind: "error" });
    } else if (focus === null) {
      this.post({ kind: "empty" });
    } else {
      this.post({ kind: "flow", focus, stale: this.stale });
    }
  }

  /** Sends a state to the page, unless the page already shows exactly that. */
  private post(state: FlowState): void {
    const serialized = JSON.stringify(state);
    if (serialized !== this.posted) {
      this.posted = serialized;
      void this.panel?.webview.postMessage(state);
    }
  }

  private shell(webview: vscode.Webview, media: vscode.Uri, codicons: vscode.Uri): string {
    const script = nonce();
    const uri = (folder: vscode.Uri, file: string) => webview.asWebviewUri(vscode.Uri.joinPath(folder, file));
    return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src ${webview.cspSource}; font-src ${webview.cspSource}; script-src 'nonce-${script}';">
  <link rel="stylesheet" href="${uri(codicons, "codicon.css")}">
  <link rel="stylesheet" href="${uri(media, "flow.css")}">
  <title>${TITLE}</title>
</head>
<body>
  <main id="root"></main>
  <script nonce="${script}" src="${uri(media, "flow.js")}"></script>
</body>
</html>`;
  }
}
