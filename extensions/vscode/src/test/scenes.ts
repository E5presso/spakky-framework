import * as fs from "fs";
import * as path from "path";
import * as vscode from "vscode";
import type { SpakkyExtension } from "../extension";

const WAIT_MS = 30_000;
const POLL_MS = 200;
const SETTLE_MS = 1_500;
/** Pods whose dependencies and uses the pod view shows open in its picture. */
const EXPANDED_PODS = ["BillingHandler", "SearchIndexHandler", "S3BlobStorage"];
const POD_DEPTH = 2;
const FLOW_EDITOR_SHARE = 0.36;

function pause(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function until(read: () => boolean | Promise<boolean>, what: string): Promise<void> {
  const deadline = Date.now() + WAIT_MS;
  while (Date.now() < deadline) {
    if (await read()) {
      return;
    }
    await pause(POLL_MS);
  }
  throw new Error(`Timed out waiting for ${what}`);
}

/** Tells `screenshots.ts` that the window shows this scene, and waits until it has been captured. */
async function shoot(scene: string): Promise<void> {
  const scenes = process.env.SPAKKY_SCENES!;
  await vscode.commands.executeCommand("notifications.clearAll");
  await pause(SETTLE_MS);
  fs.writeFileSync(path.join(scenes, `${scene}.ready`), "");
  await until(() => fs.existsSync(path.join(scenes, `${scene}.done`)), `the capture of ${scene}`);
}

async function open(root: string, file: string, text: string, column = 0): Promise<vscode.TextEditor> {
  const document = await vscode.workspace.openTextDocument(path.join(root, file));
  const editor = await vscode.window.showTextDocument(document, vscode.ViewColumn.One);
  for (let line = 0; line < document.lineCount; line++) {
    const at = document.lineAt(line).text.indexOf(text);
    if (at >= 0) {
      const position = new vscode.Position(line, at + column);
      editor.selection = new vscode.Selection(position, position);
      editor.revealRange(new vscode.Range(position, position), vscode.TextEditorRevealType.InCenter);
      return editor;
    }
  }
  throw new Error(`"${text}" is not in ${file}`);
}

/** Arranges the window for each picture of the README, one after another. */
export async function run(): Promise<void> {
  const root = vscode.workspace.workspaceFolders![0].uri.fsPath;
  const storage = await open(root, "storage/service.py", "storage: IBlobStorage");
  const spakky = (await vscode.extensions.getExtension("spakky.spakky")!.activate()) as SpakkyExtension;
  await until(async () => {
    const lenses = await vscode.commands.executeCommand<vscode.CodeLens[]>(
      "vscode.executeCodeLensProvider",
      storage.document.uri,
    );
    return lenses !== undefined && lenses.length > 0;
  }, "code lenses");
  await vscode.commands.executeCommand("workbench.action.closeSidebar");
  await vscode.commands.executeCommand("workbench.action.closePanel");
  await vscode.commands.executeCommand("editor.action.showHover");
  await shoot("feature-injection");

  await open(root, "billing/service.py", "InvoiceIssued(document_id");
  await until(
    () => vscode.languages.getDiagnostics(vscode.Uri.file(path.join(root, "billing", "service.py"))).length > 0,
    "diagnostics",
  );
  await vscode.commands.executeCommand("workbench.actions.view.problems");
  await shoot("feature-diagnostics");

  await vscode.commands.executeCommand("workbench.action.closePanel");
  await vscode.commands.executeCommand("spakky.refreshPods");
  await vscode.commands.executeCommand("workbench.view.extension.spakky");
  await pause(SETTLE_MS);
  for (const service of spakky.podTree.getChildren()) {
    for (const kind of service.children) {
      await spakky.podView.reveal(kind, { expand: false, select: false, focus: false });
      for (const pod of kind.children.filter((row) => EXPANDED_PODS.includes(String(row.label)))) {
        await spakky.podView.reveal(pod, { expand: POD_DEPTH, select: false, focus: false });
      }
    }
  }
  await shoot("feature-pods");

  await vscode.commands.executeCommand("workbench.action.closeSidebar");
  await vscode.commands.executeCommand("workbench.action.closeAllEditors");
  await open(root, "search/service.py", "async def index", 12);
  await vscode.commands.executeCommand("spakky.showEventFlow");
  await vscode.commands.executeCommand("vscode.setEditorLayout", {
    orientation: 0,
    groups: [{ size: FLOW_EDITOR_SHARE }, { size: 1 - FLOW_EDITOR_SHARE }],
  });
  await shoot("feature-event-flow");
}
