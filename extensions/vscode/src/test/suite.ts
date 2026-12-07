import * as assert from "assert";
import * as fs from "fs";
import * as path from "path";
import * as vscode from "vscode";

const WAIT_MS = 30_000;
const POLL_MS = 200;

async function until<T>(read: () => T | undefined | Promise<T | undefined>, what: string): Promise<T> {
  const deadline = Date.now() + WAIT_MS;
  while (Date.now() < deadline) {
    const value = await read();
    if (value !== undefined) {
      return value;
    }
    await new Promise((resolve) => setTimeout(resolve, POLL_MS));
  }
  throw new Error(`Timed out waiting for ${what}`);
}

function lineOf(document: vscode.TextDocument, text: string): number {
  for (let line = 0; line < document.lineCount; line++) {
    if (document.lineAt(line).text.includes(text)) {
      return line;
    }
  }
  throw new Error(`"${text}" is not in ${document.uri.fsPath}`);
}

/** Opens the sample project's storage service and checks what the extension adds to it. */
export async function run(): Promise<void> {
  const root = vscode.workspace.workspaceFolders![0].uri.fsPath;
  const document = await vscode.workspace.openTextDocument(path.join(root, "storage", "service.py"));
  await vscode.window.showTextDocument(document);
  await vscode.extensions.getExtension("spakky.spakky")!.activate();

  const lenses = await until(async () => {
    const found = await vscode.commands.executeCommand<vscode.CodeLens[]>(
      "vscode.executeCodeLensProvider",
      document.uri,
    );
    return found && found.length > 0 ? found : undefined;
  }, "code lenses");
  const titles = lenses.map((lens) => lens.command?.title);
  assert.ok(titles.includes("storage ← S3BlobStorage"), `pod lens missing: ${titles.join(" | ")}`);
  assert.ok(titles.includes("pod: injected into 4 places"));
  assert.ok(titles.some((title) => title?.startsWith("DocumentRegistered: received by 1 handler")));

  const parameter = lineOf(document, "def __init__(self, storage: IBlobStorage) -> None:");
  const targets = await vscode.commands.executeCommand<(vscode.Location | vscode.LocationLink)[]>(
    "vscode.executeImplementationProvider",
    document.uri,
    new vscode.Position(parameter, document.lineAt(parameter).text.indexOf("storage")),
  );
  const lines = targets.map((target) => ("targetRange" in target ? target.targetRange : target.range).start.line);
  assert.deepStrictEqual(lines, [lineOf(document, "class S3BlobStorage")]);

  const billing = vscode.Uri.file(path.join(root, "billing", "service.py"));
  const diagnostics = await until(() => {
    const found = vscode.languages.getDiagnostics(billing);
    return found.length > 0 ? found : undefined;
  }, "diagnostics of billing/service.py");
  const cycle = diagnostics.find((diagnostic) => diagnostic.message.startsWith("Event cycle: "));
  assert.ok(cycle, "event cycle diagnostic missing");
  assert.strictEqual(cycle.severity, vscode.DiagnosticSeverity.Error);

  await vscode.commands.executeCommand("spakky.showEventFlow");
  await vscode.commands.executeCommand("spakky.refreshPods");

  const commands = await vscode.commands.getCommands(true);
  for (const command of ["spakky.restartServer", "spakky.showOutput"]) {
    assert.ok(commands.includes(command), `${command} is not registered`);
  }
  await vscode.commands.executeCommand("spakky.restartServer");
  const again = await until(async () => {
    const found = await vscode.commands.executeCommand<vscode.CodeLens[]>(
      "vscode.executeCodeLensProvider",
      document.uri,
    );
    return found && found.length > 0 ? found : undefined;
  }, "code lenses after a restart");
  assert.strictEqual(again.length, lenses.length);

  const report = process.env.SPAKKY_TEST_REPORT;
  if (report) {
    fs.writeFileSync(
      report,
      JSON.stringify(
        {
          editor: `${vscode.env.appName} ${vscode.version}`,
          lenses: titles,
          implementationLines: lines.map((line) => line + 1),
          billingDiagnostics: diagnostics.map((d) => `${d.range.start.line + 1}: ${d.message}`),
        },
        null,
        2,
      ),
    );
  }
}
