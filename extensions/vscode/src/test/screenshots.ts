import * as fs from "fs";
import * as os from "os";
import * as path from "path";
import { runTests } from "@vscode/test-electron";

/**
 * Captures the pictures of `images/` that show the editor.
 *
 * Opens `src/test/workspace` in a real editor, lets `scenes.ts` arrange one feature at a
 * time, and saves what the editor window renders through the Chrome DevTools Protocol.
 *
 * SPAKKY_TEST_EDITOR: path of the editor executable. Unset: downloads VS Code.
 * SPAKKY_LANGUAGE_SERVER: path of the spakky-analyzer executable. Unset: the one in `bin/`.
 * SPAKKY_SCREENSHOT_THEME: colour theme of the editor. Unset: "Default Dark Modern".
 * SPAKKY_SCREENSHOT_DIRECTORY: where the pictures go. Unset: `images/`.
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
  "telemetry.telemetryLevel": "off",
  "update.mode": "none",
  "extensions.ignoreRecommendations": true,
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

async function main(): Promise<void> {
  const extension = path.resolve(__dirname, "..", "..");
  const scratch = fs.mkdtempSync(path.join(os.tmpdir(), "spakky-vscode-screenshots-"));
  const scenes = path.join(scratch, "scenes");
  const user = path.join(scratch, "user");
  fs.mkdirSync(scenes);
  fs.mkdirSync(path.join(user, "User"), { recursive: true });
  const theme = process.env.SPAKKY_SCREENSHOT_THEME ?? SETTINGS["workbench.colorTheme"];
  const pictures = process.env.SPAKKY_SCREENSHOT_DIRECTORY ?? path.join(extension, "images");
  fs.writeFileSync(
    path.join(user, "User", "settings.json"),
    JSON.stringify({ ...SETTINGS, "workbench.colorTheme": theme }),
  );

  let busy = false;
  const poll = setInterval(() => {
    const ready = fs.readdirSync(scenes).find((name) => name.endsWith(READY_SUFFIX));
    if (!ready || busy) {
      return;
    }
    busy = true;
    const scene = ready.slice(0, -READY_SUFFIX.length);
    capture(path.join(pictures, `${scene}.png`))
      .catch((error) => console.error(`${scene}: ${String(error)}`))
      .finally(() => {
        fs.renameSync(path.join(scenes, ready), path.join(scenes, scene + DONE_SUFFIX));
        busy = false;
      });
  }, POLL_MS);

  try {
    await runTests({
      vscodeExecutablePath: process.env.SPAKKY_TEST_EDITOR,
      extensionDevelopmentPath: extension,
      extensionTestsPath: path.resolve(__dirname, "scenes"),
      extensionTestsEnv: { SPAKKY_SCENES: scenes, SPAKKY_LANGUAGE: process.env.SPAKKY_LANGUAGE ?? "" },
      launchArgs: [
        path.join(extension, "src", "test", "workspace"),
        "--disable-workspace-trust",
        `--remote-debugging-port=${DEBUG_PORT}`,
        `--user-data-dir=${user}`,
        `--extensions-dir=${path.join(scratch, "extensions")}`,
      ],
    });
  } finally {
    clearInterval(poll);
  }
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
