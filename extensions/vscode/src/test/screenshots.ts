import * as fs from "fs";
import * as os from "os";
import * as path from "path";
import { runTests } from "@vscode/test-electron";
import { createFixture, OFFLINE } from "./fixture";

/**
 * Captures the pictures of `images/` that show the editor.
 *
 * Opens `src/test/workspace` in a real editor, then a Spakky project in another one, lets
 * `scenes.ts` arrange one feature at a time, and saves what the editor window renders
 * through the Chrome DevTools Protocol.
 *
 * SPAKKY_TEST_EDITOR: path of the editor executable. Unset: downloads VS Code.
 * SPAKKY_LANGUAGE_SERVER: path of the spakky executable. Unset: the one in `bin/`.
 * SPAKKY_SCREENSHOT_THEME: colour theme of the editor. Unset: "Default Dark Modern".
 * SPAKKY_SCREENSHOT_DIRECTORY: where the pictures go. Unset: `images/`, and only the `feature-*`
 *   pictures of the README are saved; the pictures of the other states (empty, failed, in progress) are not.
 * SPAKKY_SCENES_ONLY: `pods` or `project`, to open only one of the two editors. Unset: both.
 * SPAKKY_LANGUAGE: language of the extension's own words, such as `ko`. Unset: the editor's display language.
 */
const DEBUG_PORT = 9339;
const POLL_MS = 200;
const WIDTH = 1200;
const HEIGHT = 720;
const SCALE = 1.5;
const TITLE_BAR_HEIGHT = 32;
const READY_SUFFIX = ".ready";
const DONE_SUFFIX = ".done";
/** A scene asks for keys with a file of this suffix: `{"text": "..."}` or `{"key": "Enter"}`. */
const INPUT_SUFFIX = ".input";
/** The pictures the README shows. */
const FEATURE_PREFIX = "feature-";
const KEY_CODES: Record<string, number> = { Enter: 13, Escape: 27, ArrowDown: 40 };

const SETTINGS = {
  "workbench.startupEditor": "none",
  "workbench.colorTheme": "Default Dark Modern",
  "workbench.secondarySideBar.defaultVisibility": "hidden",
  "workbench.layoutControl.enabled": false,
  "workbench.tips.enabled": false,
  "window.commandCenter": false,
  "chat.commandCenter.enabled": false,
  "chat.disableAIFeatures": true,
  "editor.minimap.enabled": false,
  "editor.stickyScroll.enabled": false,
  "editor.fontSize": 13,
  "breadcrumbs.enabled": false,
  "git.enabled": false,
  // The virtualenv of the fixture project holds one installed plugin; it is not part of the pictures.
  "files.exclude": { "**/.venv": true },
  "telemetry.telemetryLevel": "off",
  "update.mode": "none",
  "extensions.ignoreRecommendations": true,
  "workbench.editor.empty.hint": "hidden",
  "terminal.integrated.shellIntegration.enabled": false,
};

interface Target {
  type: string;
  url: string;
  webSocketDebuggerUrl: string;
}

interface Socket {
  addEventListener(type: "open" | "message" | "error", listener: (event: { data: string }) => void): void;
  send(data: string): void;
  close(): void;
}

// Node 22 and later have a WebSocket client built in; @types/node 20 does not declare it.
declare const WebSocket: new (url: string) => Socket;

/** Sends DevTools commands to the editor window, one after another, and returns the last result. */
async function devtools(commands: { method: string; params?: object }[]): Promise<Record<string, string>> {
  const targets = (await (await fetch(`http://127.0.0.1:${DEBUG_PORT}/json/list`)).json()) as Target[];
  const target = targets.find((candidate) => candidate.type === "page" && candidate.url.includes("workbench"));
  if (!target) {
    throw new Error("The editor window is not among the DevTools targets.");
  }
  const socket = new WebSocket(target.webSocketDebuggerUrl);
  return new Promise((resolve, reject) => {
    socket.addEventListener("error", () => reject(new Error("DevTools connection failed.")));
    socket.addEventListener("open", () => {
      commands.forEach((command, index) => socket.send(JSON.stringify({ id: index + 1, ...command })));
    });
    socket.addEventListener("message", (event) => {
      const answer = JSON.parse(event.data) as { id?: number; result?: Record<string, string>; error?: object };
      if (answer.error) {
        reject(new Error(JSON.stringify(answer.error)));
      }
      if (answer.id === commands.length) {
        socket.close();
        resolve(answer.result ?? {});
      }
    });
  });
}

async function capture(file: string): Promise<void> {
  const result = await devtools([
    {
      method: "Emulation.setDeviceMetricsOverride",
      params: { width: WIDTH, height: HEIGHT, deviceScaleFactor: SCALE, mobile: false },
    },
    {
      method: "Page.captureScreenshot",
      params: {
        format: "png",
        // Leaves out the title bar, which reads "[Extension Development Host]" in a test window.
        clip: { x: 0, y: TITLE_BAR_HEIGHT, width: WIDTH, height: HEIGHT - TITLE_BAR_HEIGHT, scale: 1 },
      },
    },
  ]);
  fs.writeFileSync(file, Buffer.from(result.data, "base64"));
}

/** Types into whatever has the keyboard focus in the editor window. */
async function type(input: { text?: string; key?: string }): Promise<void> {
  if (input.text !== undefined) {
    await devtools([{ method: "Input.insertText", params: { text: input.text } }]);
  }
  if (input.key !== undefined) {
    const key = { key: input.key, code: input.key, windowsVirtualKeyCode: KEY_CODES[input.key] };
    await devtools([
      { method: "Input.dispatchKeyEvent", params: { type: "keyDown", ...key } },
      { method: "Input.dispatchKeyEvent", params: { type: "keyUp", ...key } },
    ]);
  }
}

async function main(): Promise<void> {
  const extension = path.resolve(__dirname, "..", "..");
  const scratch = fs.mkdtempSync(path.join(os.tmpdir(), "spakky-vscode-screenshots-"));
  const scenes = path.join(scratch, "scenes");
  const user = path.join(scratch, "user");
  fs.mkdirSync(scenes);
  fs.mkdirSync(path.join(user, "User"), { recursive: true });
  const theme = process.env.SPAKKY_SCREENSHOT_THEME ?? SETTINGS["workbench.colorTheme"];
  const chosen = process.env.SPAKKY_SCREENSHOT_DIRECTORY;
  const pictures = chosen ?? path.join(extension, "images");
  const saved = (scene: string) => Boolean(chosen) || scene.startsWith(FEATURE_PREFIX);
  fs.writeFileSync(
    path.join(user, "User", "settings.json"),
    JSON.stringify({ ...SETTINGS, "workbench.colorTheme": theme }),
  );

  let busy = false;
  const poll = setInterval(() => {
    const names = fs.readdirSync(scenes);
    const ready = names.find((name) => name.endsWith(READY_SUFFIX) || name.endsWith(INPUT_SUFFIX));
    if (!ready || busy) {
      return;
    }
    busy = true;
    const keys = ready.endsWith(INPUT_SUFFIX);
    const scene = ready.slice(0, -(keys ? INPUT_SUFFIX : READY_SUFFIX).length);
    const work = keys
      ? type(JSON.parse(fs.readFileSync(path.join(scenes, ready), "utf8")) as { text?: string; key?: string })
      : saved(scene)
        ? capture(path.join(pictures, `${scene}.png`))
        : Promise.resolve();
    work
      .catch((error) => console.error(`${scene}: ${String(error)}`))
      .finally(() => {
        fs.renameSync(path.join(scenes, ready), path.join(scenes, scene + DONE_SUFFIX));
        busy = false;
      });
  }, POLL_MS);

  const only = process.env.SPAKKY_SCENES_ONLY;
  const fixture = createFixture(extension);
  const editors = [
    { set: "pods", folder: path.join(extension, "src", "test", "workspace"), environment: OFFLINE },
    { set: "project", folder: fixture.project, environment: fixture.environment },
  ].filter((editor) => !only || editor.set === only);
  try {
    for (const editor of editors) {
      // The editor shows `package.nls.<language>.json` only for a language whose pack it knows. `languagepacks.json`
      // of an editor that has the pack installed says where the pack is. The second editor showed English again
      // when the file was copied once, so each editor gets a fresh copy.
      if (process.env.SPAKKY_LANGUAGE_PACKS) {
        fs.copyFileSync(process.env.SPAKKY_LANGUAGE_PACKS, path.join(user, "languagepacks.json"));
      }
      await runTests({
        vscodeExecutablePath: process.env.SPAKKY_TEST_EDITOR,
        extensionDevelopmentPath: extension,
        extensionTestsPath: path.resolve(__dirname, "scenes"),
        extensionTestsEnv: {
          ...editor.environment,
          SPAKKY_SCENES: scenes,
          SPAKKY_SCENE_SET: editor.set,
          SPAKKY_LANGUAGE: process.env.SPAKKY_LANGUAGE ?? "",
        },
        launchArgs: [
          editor.folder,
          "--disable-workspace-trust",
          `--remote-debugging-port=${DEBUG_PORT}`,
          `--user-data-dir=${user}`,
          `--extensions-dir=${path.join(scratch, "extensions")}`,
          // The names of the views and commands come from `package.nls.<language>.json`, which the editor picks.
          ...(process.env.SPAKKY_LANGUAGE ? [`--locale=${process.env.SPAKKY_LANGUAGE}`] : []),
        ],
      });
    }
  } finally {
    clearInterval(poll);
    fs.rmSync(fixture.root, { recursive: true, force: true });
    fs.rmSync(scratch, { recursive: true, force: true });
  }
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
