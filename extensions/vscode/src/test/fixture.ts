import { execFileSync } from "child_process";
import * as fs from "fs";
import * as os from "os";
import * as path from "path";

/** A Spakky project in a scratch folder, and a stand-in for `uv`, for the tests and pictures. */
export interface Fixture {
  /** Scratch folder that holds everything below; remove it when done. */
  root: string;
  /** The project `shop`: what `spakky init` writes, plus the files of `src/test/project`. */
  project: string;
  /** An empty folder for projects a test creates. */
  scratch: string;
  /** Environment of the editor: the stand-in for `uv`, and the file that steers it. */
  environment: Record<string, string>;
}

const PROJECT_NAME = "shop";
/** Where a virtualenv keeps the installed distributions; `spakky` looks for plugins there. */
const SITE_PACKAGES = path.join(".venv", "lib", "python3.12", "site-packages");

/** An invented plugin of another publisher, as the online plugin list would hold it. */
const COMMUNITY_PLUGIN = {
  name: "mongodb",
  package: "spakky-mongodb",
  publisher: "community",
  category: "data",
  description: { en: "MongoDB repositories with Motor", ko: "Motor로 만드는 MongoDB repository" },
  core: ["spakky-data"],
  dependencies: [],
  version: "0.2.0",
  serial: 1,
  env: [{ name: "SPAKKY_MONGODB_URL", example: "mongodb://localhost:27017", required: true, set: false }],
};

/** The editor of a test never asks the network for the plugin list. */
export const OFFLINE = { SPAKKY_OFFLINE: "1" };

/**
 * Writes a plugin list beside the fixture: the one built into `spakky` and one invented
 * community plugin. `spakky` reads it through a `file://` address instead of the network.
 */
function writePluginList(extension: string, root: string): string {
  const builtin = JSON.parse(fs.readFileSync(path.join(extension, "..", "spakky-cli", "plugins.json"), "utf8"));
  const file = path.join(root, "plugins.json");
  fs.writeFileSync(file, JSON.stringify({ ...builtin, packages: [...builtin.packages, COMMUNITY_PLUGIN] }));
  return file;
}

/** Installs an invented plugin no list has into the project's environment, as files. */
function installUnlistedPlugin(project: string): void {
  const site = path.join(project, SITE_PACKAGES);
  const information = path.join(site, "acme_notes-0.3.0.dist-info");
  fs.mkdirSync(information, { recursive: true });
  fs.writeFileSync(path.join(information, "METADATA"), "Metadata-Version: 2.4\nName: acme-notes\nVersion: 0.3.0\nSummary: Notes on orders\n");
  fs.writeFileSync(path.join(information, "entry_points.txt"), "[spakky.plugins]\nacme-notes = acme_notes.main:initialize\n");
  fs.mkdirSync(path.join(site, "acme_notes"));
  fs.writeFileSync(
    path.join(site, "acme_notes", "spakky-plugin.toml"),
    'schema = 1\ncategory = "data"\n\n[description]\nen = "Notes on orders"\nko = "주문에 붙이는 메모"\n',
  );
}

/**
 * Adds a linked worktree inside the project, as git records one: a folder in
 * `.git/worktrees/` whose `gitdir` file names the `.git` file of the worktree, and in the
 * worktree a copy of the project's `pyproject.toml`.
 */
function addLinkedWorktree(project: string): void {
  const worktree = path.join(project, ".claude", "worktrees", "agent-1");
  const record = path.join(project, ".git", "worktrees", "agent-1");
  fs.mkdirSync(worktree, { recursive: true });
  fs.mkdirSync(record, { recursive: true });
  fs.writeFileSync(path.join(record, "gitdir"), `${path.join(worktree, ".git")}\n`);
  fs.writeFileSync(path.join(worktree, ".git"), `gitdir: ${record}\n`);
  fs.copyFileSync(path.join(project, "pyproject.toml"), path.join(worktree, "pyproject.toml"));
}

/**
 * Writes the fixture with the `spakky` executable itself, so the project is always what the
 * current `spakky init` creates. The stand-in for `uv` is a shell script, so this is for
 * macOS and Linux.
 */
export function createFixture(extension: string): Fixture {
  const root = fs.mkdtempSync(path.join(fs.realpathSync(os.tmpdir()), "spakky-vscode-project-"));
  const spakky = process.env.SPAKKY_LANGUAGE_SERVER ?? path.join(extension, "bin", "spakky");
  execFileSync(
    spakky,
    ["init", PROJECT_NAME, "--template", "web", "--plugin", "sqlalchemy", "--no-sync", "--dir", root, "--json"],
    { stdio: "pipe", env: { ...process.env, ...OFFLINE } },
  );
  const project = path.join(root, PROJECT_NAME);
  fs.cpSync(path.join(extension, "src", "test", "project"), project, { recursive: true });
  installUnlistedPlugin(project);
  addLinkedWorktree(project);
  const cache = path.join(root, "cache");
  fs.mkdirSync(cache);
  const scratch = path.join(root, "new");
  fs.mkdirSync(scratch);
  const uv = path.join(root, "uv");
  const script = path.join(extension, "src", "test", "fake-uv.js");
  fs.writeFileSync(uv, `#!/bin/sh\nexec "${process.execPath}" "${script}" "$@"\n`, { mode: 0o755 });
  const control = path.join(root, "uv-control.json");
  fs.writeFileSync(control, "{}");
  return {
    root,
    project,
    scratch,
    environment: {
      SPAKKY_UV: uv,
      SPAKKY_FAKE_UV_CONTROL: control,
      SPAKKY_TEST_SCRATCH: scratch,
      SPAKKY_LANGUAGE_SERVER: spakky,
      SPAKKY_CATALOG_URL: `file://${writePluginList(extension, root)}`,
      SPAKKY_CACHE_DIR: cache,
    },
  };
}
