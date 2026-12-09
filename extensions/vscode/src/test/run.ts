import * as os from "os";
import * as path from "path";
import * as fs from "fs";
import { runTests } from "@vscode/test-electron";
import { createFixture, OFFLINE } from "./fixture";

/**
 * Runs the checks in `suite.ts` inside a real editor, then those in `projectSuite.ts` in
 * another one that has a Spakky project open.
 *
 * SPAKKY_TEST_EDITOR: path of the editor executable (VS Code or a fork). Unset: downloads VS Code.
 * SPAKKY_TEST_WORKSPACE: folder of a Spakky project to open. Unset: `src/test/workspace`.
 * SPAKKY_LANGUAGE_SERVER: path of the spakky executable. Unset: the one `npm run bundle` put in `bin/`.
 */
async function main(): Promise<void> {
  const workspace =
    process.env.SPAKKY_TEST_WORKSPACE ?? path.resolve(__dirname, "..", "..", "src", "test", "workspace");
  const scratch = path.join(os.tmpdir(), `spakky-vscode-test-${process.pid}`);
  const extension = path.resolve(__dirname, "..", "..");
  const launch = (folder: string, user: string) => [
    folder,
    "--disable-extensions",
    "--disable-workspace-trust",
    `--user-data-dir=${path.join(scratch, user)}`,
    `--extensions-dir=${path.join(scratch, "extensions")}`,
  ];
  await runTests({
    vscodeExecutablePath: process.env.SPAKKY_TEST_EDITOR,
    extensionDevelopmentPath: extension,
    extensionTestsPath: path.resolve(__dirname, "suite"),
    extensionTestsEnv: OFFLINE,
    launchArgs: launch(workspace, "user"),
  });
  const fixture = createFixture(extension);
  try {
    await runTests({
      vscodeExecutablePath: process.env.SPAKKY_TEST_EDITOR,
      extensionDevelopmentPath: extension,
      extensionTestsPath: path.resolve(__dirname, "projectSuite"),
      extensionTestsEnv: fixture.environment,
      launchArgs: launch(fixture.project, "project-user"),
    });
  } finally {
    fs.rmSync(fixture.root, { recursive: true, force: true });
    fs.rmSync(scratch, { recursive: true, force: true });
  }
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
