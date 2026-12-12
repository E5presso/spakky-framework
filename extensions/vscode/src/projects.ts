import * as fs from "fs";
import * as path from "path";
import * as vscode from "vscode";
import { Cli, CliError } from "./cli";
import { ProjectsState, stateOf } from "./projectsState";

export { ProjectsState } from "./projectsState";
import { Catalog, CatalogPackage, CheckReport, InfoProject, InfoReport, Route } from "./cliModel";
import { isSpakkyProject } from "./runState";
import { excludeGlob, isInside, worktreeIn, worktreeRootOf } from "./worktrees";

const MANIFEST = "pyproject.toml";
const MANIFEST_PATTERN = `**/${MANIFEST}`;
const LOCK_PATTERN = "**/uv.lock";
const SKIPPED = [".venv", "venv", "node_modules", ".git", "dist", "build", "__pycache__"].map((name) => `**/${name}/**`);
const MANIFEST_LIMIT = 200;
const REFRESH_DELAY_MS = 400;
/** Context key the welcome texts of the views read: `loading`, `missing`, `none` or `some`. */
const STATE_CONTEXT = "spakky.projects";

/** A path with its symbolic links resolved; the path itself when it does not exist. */
async function realPath(file: string): Promise<string> {
  try {
    return await fs.promises.realpath(file);
  } catch {
    return file;
  }
}

/** One folder with `[tool.spakky]` in its `pyproject.toml`, as `spakky info` describes it. */
export interface Project {
  directory: string;
  /** `[project] name`, or the folder name when the manifest has none. */
  name: string;
  info: InfoProject;
  /** Version of the `spakky` executable that answered. */
  cliVersion: string;
  routes: Route[];
  /** Plugins installed in the project's environment that the plugin list does not have. */
  installed: CatalogPackage[];
  /** Why the routes could not be read, in the command's words. */
  routesError?: string;
}

/** `missing`: no executable. `none`: no project in the workspace. */


/**
 * The Spakky projects of the workspace and what the `spakky` command says about each.
 *
 * The views draw from it and listen to `onDidChange`. It reads again when a
 * `pyproject.toml` or `uv.lock` changes.
 */
export class ProjectStore implements vscode.Disposable {
  private readonly changed = new vscode.EventEmitter<void>();
  readonly onDidChange = this.changed.event;
  private readonly disposables: vscode.Disposable[] = [this.changed];
  private timer: NodeJS.Timeout | undefined;
  private reading = 0;
  /** Folders of the linked worktrees of the workspace's repositories, as of the last read. */
  private worktrees: string[] = [];
  projects: Project[] = [];
  catalog: Catalog | undefined;
  state: ProjectsState = "loading";
  /** The last result of `spakky check` per project folder. */
  readonly checks = new Map<string, CheckReport>();
  /** Project folders `spakky check` is running in. */
  readonly checking = new Set<string>();

  constructor(private readonly cli: Cli) {
    for (const pattern of [MANIFEST_PATTERN, LOCK_PATTERN]) {
      const watcher = vscode.workspace.createFileSystemWatcher(pattern);
      this.disposables.push(
        watcher,
        watcher.onDidChange((file) => this.changedFile(file)),
        watcher.onDidCreate((file) => this.changedFile(file)),
        watcher.onDidDelete((file) => this.changedFile(file)),
      );
    }
    this.disposables.push(vscode.workspace.onDidChangeWorkspaceFolders(() => this.schedule()));
  }

  dispose(): void {
    clearTimeout(this.timer);
    for (const disposable of this.disposables) {
      disposable.dispose();
    }
  }

  /** Reads again shortly, once the files have stopped changing (`uv add` writes several). */
  schedule(): void {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => void this.refresh(), REFRESH_DELAY_MS);
  }

  /** A manifest or lock file in a linked worktree is no reason to read again: its projects are not shown. */
  private changedFile(file: vscode.Uri): void {
    if (!isInside(file.fsPath, this.worktrees)) {
      this.schedule();
    }
  }

  /** Tells the views that something they draw from outside the projects changed. */
  touch(): void {
    this.changed.fire();
  }

  /** The project a file or folder belongs to: the one whose folder is the nearest above it. */
  projectOf(file: string): Project | undefined {
    return [...this.projects]
      .sort((left, right) => right.directory.length - left.directory.length)
      .find((project) => file === project.directory || file.startsWith(project.directory + path.sep));
  }

  /**
   * The linked worktrees inside the workspace folders that are the root of a repository: a
   * copy of the whole repository each (an agent's, a review's), so its projects are the
   * same ones again. Each is named as the editor names the files in it.
   */
  private async linkedWorktrees(folders: readonly vscode.Uri[]): Promise<string[]> {
    const found: string[] = [];
    for (const folder of folders) {
      const registry = vscode.Uri.joinPath(folder, ".git", "worktrees");
      let names: string[];
      try {
        names = (await vscode.workspace.fs.readDirectory(registry)).map(([name]) => name);
      } catch {
        // No repository here, or the folder is a worktree itself: nothing to leave out.
        continue;
      }
      const realFolder = await realPath(folder.fsPath);
      for (const name of names) {
        try {
          const gitdir = await vscode.workspace.fs.readFile(vscode.Uri.joinPath(registry, name, "gitdir"));
          const root = worktreeRootOf(Buffer.from(gitdir).toString("utf8"));
          const inside = root && worktreeIn(folder.fsPath, realFolder, await realPath(root));
          if (inside) {
            found.push(inside);
          }
        } catch {
          // A worktree removed meanwhile; the others are still left out.
        }
      }
    }
    return found;
  }

  private async directories(): Promise<string[]> {
    const folders = (vscode.workspace.workspaceFolders ?? []).map((folder) => folder.uri);
    const worktrees = await this.linkedWorktrees(folders);
    this.worktrees = worktrees;
    const exclude = excludeGlob(SKIPPED, folders.map((folder) => folder.fsPath), worktrees);
    const manifests = await vscode.workspace.findFiles(MANIFEST_PATTERN, exclude, MANIFEST_LIMIT);
    const found: string[] = [];
    for (const manifest of manifests) {
      if (isInside(manifest.fsPath, worktrees)) {
        continue;
      }
      try {
        const text = Buffer.from(await vscode.workspace.fs.readFile(manifest)).toString("utf8");
        if (isSpakkyProject(text)) {
          found.push(path.dirname(manifest.fsPath));
        }
      } catch {
        // A manifest that vanished between the search and the read is no project.
      }
    }
    return found.sort();
  }

  /**
   * What the command says about one project. A project it cannot read (a
   * `pyproject.toml` that does not parse) is left out, so the others stay in
   * the views; the command's message is in the Spakky output channel.
   */
  private async infoOf(directory: string): Promise<InfoReport | undefined> {
    try {
      return await this.cli.info(directory);
    } catch (error) {
      if (error instanceof CliError && (error.kind === "missing" || error.kind === "usage")) {
        throw error;
      }
      return undefined;
    }
  }

  /** The plugins in the project's environment that no list knows; none when the command cannot say. */
  private async installedOf(directory: string): Promise<CatalogPackage[]> {
    try {
      return await this.cli.installedPlugins(directory);
    } catch {
      return [];
    }
  }

  /** Finds the projects and asks the command about each. */
  async refresh(): Promise<void> {
    const turn = ++this.reading;
    let state: ProjectsState = "none";
    const projects: Project[] = [];
    let catalog = this.catalog;
    try {
      const directories = await this.directories();
      if (directories.length > 0) {
        catalog = await this.cli.catalog();
      }
      for (const directory of directories) {
        const report = await this.infoOf(directory);
        if (!report?.project) {
          continue;
        }
        const project: Project = {
          directory,
          name: report.project.name ?? path.basename(directory),
          info: report.project,
          cliVersion: report.cli.version,
          routes: [],
          installed: await this.installedOf(directory),
        };
        await this.readRoutes(project);
        projects.push(project);
      }
      state = projects.length > 0 ? "some" : "none";
    } catch (error) {
      state = stateOf(error);
    }
    if (turn !== this.reading) {
      return;
    }
    this.projects = projects;
    this.catalog = catalog;
    this.state = state;
    for (const directory of [...this.checks.keys()]) {
      if (!projects.some((project) => project.directory === directory)) {
        this.checks.delete(directory);
      }
    }
    await vscode.commands.executeCommand("setContext", STATE_CONTEXT, state);
    this.changed.fire();
  }

  private async readRoutes(project: Project): Promise<void> {
    try {
      project.routes = (await this.cli.routes(project.directory)).routes;
      project.routesError = undefined;
    } catch (error) {
      // A file that does not parse: the routes of the last analysis stay.
      project.routesError = error instanceof Error ? error.message : String(error);
    }
  }

  /** Reads the entry points again; the server says when it has analyzed the saved files. */
  async refreshRoutes(): Promise<void> {
    await Promise.all(this.projects.map((project) => this.readRoutes(project)));
    this.changed.fire();
  }
}

