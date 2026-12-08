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
    { stdio: "pipe" },
  );
  const project = path.join(root, PROJECT_NAME);
  fs.cpSync(path.join(extension, "src", "test", "project"), project, { recursive: true });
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
    },
  };
}
