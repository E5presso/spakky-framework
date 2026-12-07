import * as os from "os";
import * as path from "path";
import { runTests } from "@vscode/test-electron";

/**
 * Runs the checks in `suite.ts` inside a real editor.
 *
 * SPAKKY_TEST_EDITOR: path of the editor executable (VS Code or a fork). Unset: downloads VS Code.
 * SPAKKY_TEST_WORKSPACE: folder of a Spakky project to open. Unset: `src/test/workspace`.
 * SPAKKY_LANGUAGE_SERVER: path of the spakky-analyzer executable. Unset: the one `npm run bundle` put in `bin/`.
 */
async function main(): Promise<void> {
  const workspace =
    process.env.SPAKKY_TEST_WORKSPACE ?? path.resolve(__dirname, "..", "..", "src", "test", "workspace");
  const scratch = path.join(os.tmpdir(), `spakky-vscode-test-${process.pid}`);
  await runTests({
    vscodeExecutablePath: process.env.SPAKKY_TEST_EDITOR,
    extensionDevelopmentPath: path.resolve(__dirname, "..", ".."),
    extensionTestsPath: path.resolve(__dirname, "suite"),
    launchArgs: [
      workspace,
      "--disable-extensions",
      "--disable-workspace-trust",
      `--user-data-dir=${path.join(scratch, "user")}`,
      `--extensions-dir=${path.join(scratch, "extensions")}`,
    ],
  });
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
