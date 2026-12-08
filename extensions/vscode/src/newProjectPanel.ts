import * as os from "os";
import * as path from "path";
import * as vscode from "vscode";
import { Cli, CliError, InitRequest } from "./cli";
import { Catalog, InitReport } from "./cliModel";
import { CONFIGURATION_SECTION, SERVER_SETTING } from "./locate";
import { NAME_PROBLEMS } from "./names";
import { categoryTitle } from "./pluginGroups";
import { formModel, formProblem, FormValues, preview, readFormValues } from "./projectForm";
import { t } from "./text";
import { pageOptions, pageShell } from "./webview";

const VIEW_TYPE = "spakky.newProject";
const TITLE = "New Spakky Project";
/** Global state: the folder the last project was created in. */
const DIRECTORY_STATE = "spakky.newProjectDirectory";
const SELECT = "Select Folder";
/** English words of `media/newProject.js`; the page receives them in the editor's display language. */
const PAGE_WORDS = [
  "New Spakky Project",
  "Choose a template and plugins. The preview shows what spakky init will write.",
  "Project name",
  "Python package",
  "Template",
  "Started by spakky run as: {0}",
  "Plugins",
  "Filter plugins",
  "No plugin matches the filter.",
  "{0} plugin selected.",
  "{0} plugins selected.",
  "Point at a plugin to read what it adds.",
  "Comes with the {0} template.",
  "{0} connects to {1} when the application starts, so it needs one running.",
  "Options",
  "Python version",
  "Dockerfile",
  "Also write a Dockerfile and a .dockerignore for spakky image.",
  "Location",
  "Browse…",
  "The project folder will be {0}",
  "Create Project",
  "Checking…",
  "Enter a project name first.",
  "Fix what the preview reports first.",
  "Folder under src/. Empty: the project name in snake_case.",
  "Preview",
  "Nothing to preview yet",
  "Enter a project name. The files and dependencies of the project are listed here before anything is written.",
  "This project cannot be created",
  "Folder",
  "Package",
  "Starts",
  "Files",
  "Runtime dependencies",
  "Development dependencies",
  "Output of spakky init and uv",
  "Reading the templates and plugins from spakky catalog…",
  "The spakky executable was not found",
  "spakky catalog failed",
  "The templates and plugins of this form come from the spakky executable. Set spakky.languageServer.command to its path, or install spakky-cli.",
  "Try Again",
  "Open Settings",
  "Show Output",
  "Creating {0}…",
  "spakky init writes the files, then uv resolves and installs the dependencies. This can take a minute the first time.",
  "Cancel",
  "{0} file in",
  "{0} files in",
  "Open in New Window",
  "Open in This Window",
  "Add to Workspace",
  "Spakky: Run Application starts it with {0}.",
  "Spakky: New... adds a use case, an entity or a controller.",
  "The Plugins view adds what the project needs later.",
  "{0} is ready",
  "Back to the Form",
  "Creating {0} was cancelled",
  "Could not create {0}",
  "The command was stopped. Files it had already written may remain in the project folder.",
];

/** How a created project is opened. */
export type OpenHow = "new" | "current" | "add";
const OPEN_HOWS: readonly string[] = ["new", "current", "add"];

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

/**
 * The page that creates a project with `spakky init`.
 *
 * The page only holds what was typed. The templates and plugins come from `spakky catalog`,
 * and what a project would hold from `spakky init --dry-run`, which also says why a project
 * cannot be created. The folder is chosen in the editor's own dialog and kept here.
 */
export class NewProjectPanel implements vscode.Disposable {
  private panel: vscode.WebviewPanel | undefined;
  private catalog: Catalog | undefined;
  private directory: string;
  private running: AbortController | undefined;
  private readonly createdEmitter = new vscode.EventEmitter<InitReport>();
  /** Fires when a project was created. */
  readonly onDidCreate = this.createdEmitter.event;
  /** The project the page created last. */
  created: InitReport | undefined;
  /** The last message sent to the page, for the extension's own tests. */
  lastMessage: { type: string; [key: string]: unknown } | undefined;
  /** How a created project is opened; the extension's own tests replace it. */
  open: (how: OpenHow, directory: string) => Thenable<unknown> = openProject;

  constructor(
    private readonly context: vscode.ExtensionContext,
    private readonly cli: Cli,
    private readonly output: vscode.OutputChannel,
  ) {
    this.directory = context.globalState.get<string>(DIRECTORY_STATE) ?? defaultDirectory();
  }

  dispose(): void {
    this.running?.abort();
    this.panel?.dispose();
    this.createdEmitter.dispose();
  }

  /** Opens the page, or brings it to the front. */
  show(): void {
    if (this.panel) {
      this.panel.reveal();
      return;
    }
    this.panel = vscode.window.createWebviewPanel(VIEW_TYPE, t(TITLE), vscode.ViewColumn.Active, {
      ...pageOptions(this.context.extensionUri),
      retainContextWhenHidden: true,
    });
    this.panel.iconPath = vscode.Uri.joinPath(this.context.extensionUri, "images", "activity.svg");
    this.panel.onDidDispose(() => {
      this.running?.abort();
      this.panel = undefined;
    });
    this.panel.webview.onDidReceiveMessage((message: unknown) => void this.handle(message));
    this.panel.webview.html = pageShell(this.panel.webview, this.context.extensionUri, {
      title: t(TITLE),
      style: "newProject.css",
      script: "newProject.js",
      words: PAGE_WORDS,
    });
  }

  /** Sets values of the form and the folder; the extension's own tests and pictures use it. */
  fill(values: Partial<FormValues>, directory?: string, filter?: string): void {
    if (directory) {
      this.directory = directory;
      this.post({ type: "directory", directory });
    }
    this.post({ type: "fill", values, filter });
  }

  private post(message: { type: string; [key: string]: unknown }): void {
    this.lastMessage = message;
    void this.panel?.webview.postMessage(message);
  }

  /** Does what a message of the page asks for. The extension's own tests send the same messages. */
  async handle(message: unknown): Promise<void> {
    if (typeof message !== "object" || message === null) {
      return;
    }
    const record = message as Record<string, unknown>;
    switch (record.type) {
      case "ready":
        return this.sendCatalog();
      case "plan":
        return typeof record.turn === "number" ? this.plan(record.turn, record.values) : undefined;
      case "create":
        return this.create(record.values);
      case "cancel":
        this.running?.abort();
        return;
      case "browse":
        return this.browse();
      case "open":
        if (this.created && typeof record.how === "string" && OPEN_HOWS.includes(record.how)) {
          await this.open(record.how as OpenHow, this.created.directory);
        }
        return;
      case "output":
        this.output.show();
        return;
      case "settings":
        await vscode.commands.executeCommand("workbench.action.openSettings", `${CONFIGURATION_SECTION}.${SERVER_SETTING}`);
        return;
    }
  }

  private async sendCatalog(): Promise<void> {
    try {
      this.catalog = await this.cli.catalog();
    } catch (error) {
      const missing = error instanceof CliError && error.kind === "missing";
      this.post({ type: "unavailable", reason: missing ? "missing" : "failed", message: messageOf(error) });
      return;
    }
    const model = formModel(this.catalog);
    this.post({
      type: "catalog",
      directory: this.directory,
      model: {
        templates: model.templates,
        groups: model.groups.map((group) => ({ ...group, title: t(categoryTitle(group.category)) })),
      },
    });
  }

  private request(values: FormValues): InitRequest {
    return { ...values, directory: this.directory };
  }

  /** Reads what the page sent, or says what is wrong with a field before the command sees it. */
  private read(value: unknown): FormValues | { field?: string; message: string } {
    const values = this.catalog ? readFormValues(value, this.catalog) : undefined;
    if (!values) {
      return { message: t("The form sent values this version of spakky does not know. Close the page and open it again.") };
    }
    const problem = formProblem(values);
    return problem ? { field: problem.field, message: t(NAME_PROBLEMS[problem.problem]) } : values;
  }

  private async plan(turn: number, value: unknown): Promise<void> {
    const values = this.read(value);
    if ("message" in values) {
      this.post({ type: "planError", turn, ...values });
      return;
    }
    try {
      const plan = await this.cli.init(this.request(values), true);
      this.post({ type: "plan", turn, preview: preview(plan) });
    } catch (error) {
      this.post({ type: "planError", turn, message: messageOf(error) });
    }
  }

  private async create(value: unknown): Promise<void> {
    if (this.running) {
      return;
    }
    const values = this.read(value);
    if ("message" in values) {
      // The page only sends what its preview accepted, so this is a page out of step with the extension.
      this.post({ type: "planError", turn: -1, ...values });
      return;
    }
    const running = new AbortController();
    this.running = running;
    this.post({ type: "creating", name: values.name });
    try {
      const report = await this.cli.init(this.request(values), false, {
        signal: running.signal,
        onLog: (line) => this.post({ type: "progress", line }),
      });
      this.created = report;
      await this.context.globalState.update(DIRECTORY_STATE, this.directory);
      this.post({
        type: "created",
        result: {
          project: report.project,
          directory: report.directory,
          fileCount: report.files.length,
          run: `${report.run.kind} · ${report.run.target}`,
        },
      });
      this.createdEmitter.fire(report);
    } catch (error) {
      const cancelled = error instanceof CliError && error.kind === "cancelled";
      this.post({ type: "failed", message: messageOf(error), cancelled });
    } finally {
      this.running = undefined;
    }
  }

  private async browse(): Promise<void> {
    const picked = await vscode.window.showOpenDialog({
      canSelectFiles: false,
      canSelectFolders: true,
      canSelectMany: false,
      defaultUri: vscode.Uri.file(this.directory),
      openLabel: t(SELECT),
      title: t("Folder to Create the Project In"),
    });
    if (picked?.[0]) {
      this.directory = picked[0].fsPath;
      this.post({ type: "directory", directory: this.directory });
    }
  }
}

/** Next to the open folder, or the home folder for a window without one. */
function defaultDirectory(): string {
  const folder = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath;
  return folder ? path.dirname(folder) : os.homedir();
}

function openProject(how: OpenHow, directory: string): Thenable<unknown> {
  const uri = vscode.Uri.file(directory);
  if (how === "add") {
    const count = vscode.workspace.workspaceFolders?.length ?? 0;
    return Promise.resolve(vscode.workspace.updateWorkspaceFolders(count, 0, { uri }));
  }
  return vscode.commands.executeCommand("vscode.openFolder", uri, { forceNewWindow: how === "new" });
}
