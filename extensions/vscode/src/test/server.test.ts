import * as assert from "node:assert";
import { test } from "node:test";
import { findServer, INSTALL_COMMAND, SERVER_NOT_FOUND_MESSAGE, ServerSearch } from "../server";

const WORKSPACE = "/work/lending";
const EXTENSION = "/editor/extensions/spakky";
const IN_VIRTUALENV = "/work/lending/.venv/bin/spakky-analyzer";
const BUNDLED = "/editor/extensions/spakky/bin/spakky-analyzer";
const ON_PATH = "/usr/local/bin/spakky-analyzer";

function search(files: string[], changes: Partial<ServerSearch> = {}): ServerSearch {
  return {
    override: undefined,
    configured: undefined,
    workspaceFolders: [WORKSPACE],
    extensionPath: EXTENSION,
    platform: "linux",
    searchPath: "/usr/bin:/usr/local/bin",
    exists: (file) => files.includes(file),
    ...changes,
  };
}

test("environment variable wins over everything else", () => {
  const found = findServer(
    search([IN_VIRTUALENV, BUNDLED, ON_PATH], { override: "/custom/analyzer", configured: "/set/analyzer" }),
  );
  assert.deepStrictEqual(found, { command: "/custom/analyzer", source: "environment" });
});

test("setting wins over the virtualenv, the bundled one and PATH", () => {
  const found = findServer(search([IN_VIRTUALENV, BUNDLED, ON_PATH], { configured: "/set/analyzer" }));
  assert.deepStrictEqual(found, { command: "/set/analyzer", source: "setting" });
});

test("virtualenv of the workspace folder wins over the bundled one and PATH", () => {
  const found = findServer(search([IN_VIRTUALENV, BUNDLED, ON_PATH]));
  assert.deepStrictEqual(found, { command: IN_VIRTUALENV, source: "virtualenv" });
});

test("virtualenv of a later workspace folder is used when the first has none", () => {
  const found = findServer(search([IN_VIRTUALENV, BUNDLED], { workspaceFolders: ["/work/upload", WORKSPACE] }));
  assert.deepStrictEqual(found, { command: IN_VIRTUALENV, source: "virtualenv" });
});

test("bundled executable wins over PATH", () => {
  const found = findServer(search([BUNDLED, ON_PATH]));
  assert.deepStrictEqual(found, { command: BUNDLED, source: "bundled" });
});

test("PATH is searched last, directory by directory", () => {
  const found = findServer(search([ON_PATH]));
  assert.deepStrictEqual(found, { command: ON_PATH, source: "path" });
});

test("nothing found returns undefined", () => {
  assert.strictEqual(findServer(search([])), undefined);
  assert.strictEqual(findServer(search([], { workspaceFolders: [], searchPath: undefined })), undefined);
});

test("Windows looks in .venv\\Scripts for spakky-analyzer.exe", () => {
  const installed = "C:\\work\\lending\\.venv\\Scripts\\spakky-analyzer.exe";
  const found = findServer(
    search([installed], {
      workspaceFolders: ["C:\\work\\lending"],
      extensionPath: "C:\\editor\\spakky",
      platform: "win32",
      searchPath: "C:\\tools;C:\\bin",
    }),
  );
  assert.deepStrictEqual(found, { command: installed, source: "virtualenv" });
});

test("Windows splits PATH on semicolons and looks for the .exe", () => {
  const onPath = "C:\\bin\\spakky-analyzer.exe";
  const found = findServer(
    search([onPath], {
      workspaceFolders: ["C:\\work\\lending"],
      extensionPath: "C:\\editor\\spakky",
      platform: "win32",
      searchPath: "C:\\tools;C:\\bin",
    }),
  );
  assert.deepStrictEqual(found, { command: onPath, source: "path" });
});

test("the message for a missing server names the install command", () => {
  assert.ok(SERVER_NOT_FOUND_MESSAGE.includes(INSTALL_COMMAND));
});
