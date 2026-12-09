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

/** Asks `screenshots.ts` to type into whatever has the keyboard focus, and waits until it has. */
async function type(name: string, input: { text?: string; key?: string }): Promise<void> {
  const scenes = process.env.SPAKKY_SCENES!;
  fs.writeFileSync(path.join(scenes, `${name}.input`), JSON.stringify(input));
  await until(() => fs.existsSync(path.join(scenes, `${name}.done`)), `the keys of ${name}`);
  await pause(SETTLE_MS);
}

export async function run(): Promise<void> {
  if (process.env.SPAKKY_SCENE_SET === "project") {
    await projectScenes();
  } else {
    await podScenes();
  }
}

const FORM = {
  name: "bookstore",
  package: "",
  template: "web",
  plugins: ["sqlalchemy", "redis", "opentelemetry"],
  python: "",
  docker: true,
};
/** A use case that asks for a pod nothing provides, so `spakky check` has something to report. */
const BROKEN_USE_CASE = `"""Refunds an order."""

from abc import ABC, abstractmethod

from spakky.core.stereotype.usecase import UseCase


class IPaymentGateway(ABC):
    @abstractmethod
    def refund(self, order_id: str) -> None: ...


@UseCase()
class RefundOrderUseCase:
    _gateway: IPaymentGateway

    def __init__(self, gateway: IPaymentGateway) -> None:
        self._gateway = gateway

    def execute(self, order_id: str) -> None:
        self._gateway.refund(order_id)
`;

/** Arranges the window for the pictures that need a Spakky project: creating one, and working in one. */
async function projectScenes(): Promise<void> {
  const root = vscode.workspace.workspaceFolders![0].uri.fsPath;
  const scratch = process.env.SPAKKY_TEST_SCRATCH!;
  const control = (value: object) => fs.writeFileSync(process.env.SPAKKY_FAKE_UV_CONTROL!, JSON.stringify(value));
  const spakky = (await vscode.extensions.getExtension("spakky.spakky")!.activate()) as SpakkyExtension;
  const page = spakky.newProject;
  const said = (type: string) => page.lastMessage?.type === type;
  await until(() => spakky.projects.state === "some", "the projects");
  await vscode.commands.executeCommand("workbench.action.closeSidebar");
  await vscode.commands.executeCommand("workbench.action.closePanel");

  // The form, with what it would create.
  await vscode.commands.executeCommand("spakky.newProject");
  await until(() => said("catalog"), "the catalog on the page");
  // A short folder for the pictures: the scratch folder of the test is a long path under the system's temporary one.
  const home = fs.mkdtempSync(path.join(process.platform === "win32" ? scratch : "/tmp", "projects-"));
  page.fill(FORM, home);
  await until(() => said("plan"), "the preview");
  await shoot("new-project");
  await shoot("feature-new-project");
  // The other tabs of the preview, then the pointer on a plugin: what it adds is written below the chips.
  for (const [tab, scene] of [["dependencies", "new-project-dependencies"], ["manifest", "new-project-manifest"]] as const) {
    page.fill({}, undefined, undefined, undefined, tab);
    await until(() => said("plan"), "the preview");
    await pause(SETTLE_MS);
    await shoot(scene);
  }
  page.fill({}, undefined, undefined, "redis", "files");
  await until(() => said("plan"), "the preview");
  await pause(SETTLE_MS);
  await shoot("new-project-plugin");
  // A plugin of another publisher: its chip is marked, and what is written below says nobody verified it.
  page.fill({ ...FORM, plugins: [...FORM.plugins, "mongodb"] }, undefined, undefined, "mongodb", "files");
  await until(() => said("plan"), "the preview");
  await pause(SETTLE_MS);
  await shoot("new-project-community");
  // The event template: the use case that publishes, drawn with the handler its event reaches.
  page.fill({ ...FORM, template: "event", plugins: [] }, undefined, undefined, undefined, "files");
  await until(() => said("plan"), "the preview");
  await pause(SETTLE_MS);
  page.fill({}, undefined, undefined, undefined, "files", "src/bookstore/application/usecases/place_order_use_case.py");
  await pause(SETTLE_MS);
  await shoot("new-project-event");
  page.fill(FORM, undefined, undefined, undefined, "files");
  await until(() => said("plan"), "the preview");

  // The preview goes below the form when the editor group is narrow.
  await vscode.commands.executeCommand("workbench.view.explorer");
  await vscode.commands.executeCommand("vscode.setEditorLayout", { orientation: 0, groups: [{}, {}] });
  await shoot("new-project-narrow");
  await vscode.commands.executeCommand("workbench.action.editorLayoutSingle");
  await vscode.commands.executeCommand("workbench.action.closeSidebar");

  // What the command says about a value it does not take.
  page.fill({ ...FORM, python: "2.7" });
  await until(() => said("planError"), "the refusal of the preview");
  await shoot("new-project-invalid");
  page.fill({ ...FORM, name: "" });
  await pause(SETTLE_MS);
  await shoot("new-project-empty");

  // Creating, created, and a failure of uv.
  control({ delayMs: 8_000 });
  const created = page.handle({ type: "create", values: FORM });
  await until(() => said("progress"), "the first line of uv");
  await pause(SETTLE_MS);
  await shoot("new-project-creating");
  await created;
  await until(() => said("created"), "the project");
  await shoot("new-project-created");
  control({ fail: true });
  await page.handle({ type: "create", values: { ...FORM, name: "bookstore-api" } });
  await shoot("new-project-failed");
  control({});
  fs.rmSync(home, { recursive: true, force: true });
  await vscode.commands.executeCommand("workbench.action.closeAllEditors");

  // The Dashboard and the Endpoints of a running application, with a problem `spakky check` found.
  fs.writeFileSync(path.join(root, "src", "shop", "application", "usecases", "refund_order_use_case.py"), BROKEN_USE_CASE);
  await open(root, "src/shop/interfaces/http/order_controller.py", "class OrderController");
  await vscode.commands.executeCommand("workbench.view.extension.spakky");
  // The four views as the side bar first lays them out, before any is hidden for a closer picture.
  await pause(SETTLE_MS);
  await shoot("sidebar");
  const hide = async (...views: string[]) => {
    for (const view of views) {
      await vscode.commands.executeCommand(`${view}.removeView`);
    }
  };
  await hide("spakky.pods", "spakky.plugins");
  await vscode.commands.executeCommand("spakky.dashboard.focus");
  await pause(SETTLE_MS);
  await shoot("dashboard-stopped");
  await vscode.commands.executeCommand("spakky.run");
  await until(() => spakky.runner.status(root).state === "running", "the application to run");
  await shoot("dashboard-terminal");
  await vscode.commands.executeCommand("workbench.action.closePanel");
  void vscode.commands.executeCommand("spakky.check");
  await until(() => spakky.projects.checks.has(root), "the check");
  await spakky.projects.refreshRoutes();
  await vscode.commands.executeCommand("spakky.dashboard.focus");
  await shoot("dashboard");
  await shoot("feature-dashboard");
  spakky.filterEndpoints("orders");
  await shoot("endpoints-filtered");
  spakky.filterEndpoints("no-such-route");
  await shoot("endpoints-none");
  spakky.filterEndpoints("");
  // The hovers of a running application: what it created and the requests a route served.
  for (const [scene, text, column] of [
    ["live-hover-pod", "class GreetingController", 6],
    ["live-hover-route", '@get("/{name}")', 5],
  ] as const) {
    const editor = await open(root, "src/shop/interfaces/http/greeting_controller.py", text, column);
    await until(async () => {
      const hovers = await vscode.commands.executeCommand<vscode.Hover[]>(
        "vscode.executeHoverProvider",
        editor.document.uri,
        editor.selection.active,
      );
      // The live part has a heading of its own, in the language of the pictures.
      const text = hovers.flatMap((hover) => hover.contents).map((part) => (typeof part === "string" ? part : part.value));
      return text.some((value) => value.includes("**Running application**") || value.includes("**실행 중인 앱**"));
    }, "the live part of the hover");
    await vscode.commands.executeCommand("workbench.action.closeSidebar");
    await vscode.commands.executeCommand("editor.action.showHover");
    await shoot(scene);
  }
  await vscode.commands.executeCommand("spakky.stop");
  control({ exit: 3 });
  await vscode.commands.executeCommand("spakky.run");
  await until(() => spakky.runner.status(root).state === "failed", "the application to fail");
  await vscode.commands.executeCommand("spakky.dashboard.focus");
  await shoot("dashboard-failed");
  control({});
  await vscode.commands.executeCommand("spakky.stop");
  await vscode.commands.executeCommand("workbench.action.closePanel");

  // The Plugins view: what the project has and what it can add.
  await vscode.commands.executeCommand("spakky.plugins.focus");
  await hide("spakky.dashboard", "spakky.endpoints");
  for (const row of spakky.plugins.getChildren()) {
    for (const category of row.children.slice(0, 3)) {
      await spakky.pluginView.reveal(category, { expand: true, select: false, focus: false });
    }
  }
  await shoot("plugins");
  await shoot("feature-plugins");
  void vscode.commands.executeCommand("spakky.addPlugins");
  await pause(SETTLE_MS);
  await shoot("plugins-add");
  await type("plugins-add-close", { key: "Escape" });

  // Generating code: the kinds by layer, then the name with the files it creates.
  await vscode.commands.executeCommand("workbench.view.explorer");
  void vscode.commands.executeCommand("spakky.generate");
  await pause(SETTLE_MS);
  await shoot("generate-kinds");
  await type("generate-kinds-close", { key: "Escape" });
  void vscode.commands.executeCommand("spakky.generate.entity", vscode.Uri.file(path.join(root, "src", "shop", "domain")));
  await pause(SETTLE_MS);
  await type("generate-name-typed", { text: "OrderLine" });
  await shoot("generate");
  await shoot("feature-generate");
  await type("generate-name-invalid", { text: " Item" });
  await shoot("generate-invalid");
  await type("generate-name-close", { key: "Escape" });
}

/** Arranges the window for each picture of the pods and the event flow, one after another. */
async function podScenes(): Promise<void> {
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

  // A workspace without a Spakky project: what the views say instead of rows.
  await vscode.commands.executeCommand("workbench.action.closeAllEditors");
  await vscode.commands.executeCommand("workbench.view.extension.spakky");
  await vscode.commands.executeCommand("spakky.dashboard.focus");
  await shoot("dashboard-empty");
}
