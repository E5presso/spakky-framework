import * as assert from "node:assert";
import { test } from "node:test";
import { CliError, generateArguments, initArguments, parseOutput, runArguments, runCli } from "../cli";

function failure(read: () => unknown): CliError {
  try {
    read();
  } catch (error) {
    assert.ok(error instanceof CliError);
    return error;
  }
  throw new Error("nothing was thrown");
}

test("the JSON a command printed is its result", () => {
  assert.deepStrictEqual(parseOutput('{"routes": []}', "", 0), { routes: [] });
});

test("a report printed with exit code 1 is still the result", () => {
  // `spakky check` ends with 1 when it found errors.
  const report = parseOutput<{ summary: { errors: number } }>('{"summary": {"errors": 2}}', "", 1);

  assert.strictEqual(report.summary.errors, 2);
});

test("the error a command printed keeps its kind and its message as written", () => {
  const usage = failure(() => parseOutput('{"error": {"kind": "usage", "message": "`3.012` is not a Python version"}}', "", 2));
  const failed = failure(() => parseOutput('{"error": {"kind": "failure", "message": "shop already exists"}}', "", 1));

  assert.strictEqual(usage.kind, "usage");
  assert.strictEqual(usage.message, "`3.012` is not a Python version");
  assert.strictEqual(failed.kind, "failure");
  assert.strictEqual(failed.message, "shop already exists");
});

test("output that is not JSON reports the last error line of stderr", () => {
  const crashed = failure(() => parseOutput("", "Resolved 3 packages\nerror: no such table\n", 101));
  const usage = failure(() => parseOutput("", "error: unexpected argument '--jsno' found\n\nUsage: spakky info\n", 2));
  const silent = failure(() => parseOutput("", "", null));

  assert.strictEqual(crashed.kind, "crashed");
  assert.strictEqual(crashed.message, "no such table");
  assert.strictEqual(usage.kind, "usage");
  assert.strictEqual(usage.message, "unexpected argument '--jsno' found");
  assert.strictEqual(silent.message, "spakky exited with code ?");
});

test("init arguments carry each value as one argument", () => {
  const args = initArguments(
    { name: "shop", package: "", template: "web", plugins: ["sqlalchemy", "redis"], python: "", docker: false, directory: "/work/my projects" },
    true,
  );

  assert.deepStrictEqual(args, [
    "init", "shop", "--template", "web", "--dir", "/work/my projects",
    "--plugin", "sqlalchemy", "--plugin", "redis", "--dry-run", "--json",
  ]);
});

test("init arguments name the package, the Python version and the Dockerfile only when set", () => {
  const args = initArguments(
    { name: "shop", package: "store", template: "cli", plugins: [], python: "3.13", docker: true, directory: "/work" },
    false,
  );

  assert.deepStrictEqual(args, [
    "init", "shop", "--template", "cli", "--dir", "/work", "--package", "store", "--python", "3.13", "--docker", "--json",
  ]);
});

test("init arguments ask for the text of the files only in a dry run that wants it", () => {
  const request = { name: "shop", package: "", template: "web", plugins: [], python: "", docker: false, directory: "/work" };

  assert.deepStrictEqual(initArguments(request, true, true), [
    "init", "shop", "--template", "web", "--dir", "/work", "--dry-run", "--contents", "--json",
  ]);
  assert.ok(!initArguments(request, false, true).includes("--contents"));
  assert.ok(!initArguments(request, true).includes("--contents"));
});

test("generate arguments name the folder only when one was picked", () => {
  assert.deepStrictEqual(generateArguments({ kind: "entity", name: "Order", project: "/work/shop" }, true), [
    "generate", "entity", "Order", "--project", "/work/shop", "--dry-run", "--json",
  ]);
  assert.deepStrictEqual(
    generateArguments({ kind: "usecase", name: "PlaceOrder", project: "/work/shop", path: "src/shop/orders" }, false),
    ["generate", "usecase", "PlaceOrder", "--project", "/work/shop", "--path", "src/shop/orders", "--json"],
  );
});

test("run arguments add watch, the env file and the port only when asked", () => {
  assert.deepStrictEqual(runArguments({ project: "/work/shop" }), ["run", "--project", "/work/shop"]);
  assert.deepStrictEqual(runArguments({ project: "/work/shop", watch: true, envFile: ".env.local", port: 9000 }), [
    "run", "--project", "/work/shop", "--watch", "--env-file", ".env.local", "--port", "9000",
  ]);
  assert.deepStrictEqual(runArguments({ project: "/work/shop", envFile: "", port: null }), ["run", "--project", "/work/shop"]);
});

test("a command is started without a shell and its stderr arrives line by line", async () => {
  const lines: string[] = [];
  const script = "process.stderr.write('one\\ntwo\\n'); console.log(JSON.stringify({ args: process.argv.slice(1) }));";

  const result = await runCli<{ args: string[] }>({
    command: process.execPath,
    args: ["-e", script, "--", "$(echo no)", "a b"],
    onLog: (line) => lines.push(line),
  });

  assert.deepStrictEqual(result.args, ["$(echo no)", "a b"]);
  assert.deepStrictEqual(lines, ["one", "two"]);
});

test("an executable that cannot be started is reported as missing", async () => {
  await assert.rejects(
    runCli({ command: "/nonexistent/spakky", args: ["catalog"] }),
    (error: unknown) => error instanceof CliError && error.kind === "missing",
  );
});

test("an aborted command rejects as cancelled", async () => {
  const controller = new AbortController();
  const running = runCli({
    command: process.execPath,
    args: ["-e", "process.stderr.write('started\\n'); setInterval(() => {}, 1000);"],
    signal: controller.signal,
    onLog: () => controller.abort(),
  });

  await assert.rejects(running, (error: unknown) => error instanceof CliError && error.kind === "cancelled");
});
