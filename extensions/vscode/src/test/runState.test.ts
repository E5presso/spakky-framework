import * as assert from "node:assert";
import { test } from "node:test";
import { configuredRun, Launch } from "../cliModel";
import { project } from "./fixtures";
import { baseUrl, debugConfiguration, isSpakkyProject, listenAddress, liveHoverEnv, next, runningApps, STOPPED } from "../runState";

function launch(extra: Partial<Launch> = {}): Launch {
  return {
    program: "uv",
    args: ["run", "uvicorn", "shop.main:api"],
    env_file: null,
    project: "shop",
    directory: "/work/shop",
    run: { kind: "asgi", target: "shop.main:api" },
    module: "uvicorn",
    module_args: ["shop.main:api"],
    ...extra,
  };
}

const STARTING = next(STOPPED, { type: "start", watch: true, debug: false, url: "http://127.0.0.1:8000" });

test("an application that listens runs once its port answers", () => {
  const started = next(STARTING, { type: "started", listens: true });
  const listening = next(started, { type: "listening" });

  assert.strictEqual(STARTING.state, "starting");
  assert.strictEqual(started.state, "starting");
  assert.deepStrictEqual(listening, { state: "running", watch: true, debug: false, url: "http://127.0.0.1:8000" });
});

test("an application without a port runs once its process exists", () => {
  const worker = next(STOPPED, { type: "start", watch: false, debug: false });

  assert.strictEqual(next(worker, { type: "started", listens: false }).state, "running");
});

test("an exit with a code is a failure unless the user asked for the end", () => {
  const running = next(STARTING, { type: "listening" });

  assert.deepStrictEqual(next(running, { type: "exit", code: 3, requested: false }), {
    state: "failed",
    watch: true,
    debug: false,
    exitCode: 3,
  });
  assert.strictEqual(next(running, { type: "exit", code: 143, requested: true }), STOPPED);
  assert.strictEqual(next(running, { type: "exit", code: 0, requested: false }), STOPPED);
  assert.strictEqual(next(running, { type: "exit", code: undefined, requested: false }), STOPPED);
  assert.strictEqual(next(STARTING, { type: "exit", code: 1, requested: false }).state, "failed");
});

test("an event that does not fit the state changes nothing", () => {
  const failed = next(STARTING, { type: "exit", code: 1, requested: false });

  assert.strictEqual(next(STOPPED, { type: "listening" }), STOPPED);
  assert.strictEqual(next(STOPPED, { type: "exit", code: 1, requested: false }), STOPPED);
  assert.strictEqual(next(failed, { type: "listening" }), failed);
  assert.strictEqual(next(failed, { type: "start", watch: false, debug: true }).state, "starting");
});

test("an ASGI application listens on the port of its arguments, else the default of its kind", () => {
  assert.deepStrictEqual(listenAddress(launch(), 8000), { host: "127.0.0.1", port: 8000 });
  assert.deepStrictEqual(listenAddress(launch({ module_args: ["shop.main:api", "--port", "9000"] }), 8000), {
    host: "127.0.0.1",
    port: 9000,
  });
  assert.deepStrictEqual(listenAddress(launch({ module_args: ["shop.main:api", "--host=0.0.0.0", "--port=9001"] }), 8000), {
    host: "127.0.0.1",
    port: 9001,
  });
  assert.deepStrictEqual(listenAddress(launch({ module_args: ["shop.main:api", "--host", "::1"] }), 8000), {
    host: "::1",
    port: 8000,
  });
});

test("an application of another kind, or one whose port is unknown, has no address", () => {
  const worker = launch({ run: { kind: "celery", target: "shop.main:celery" }, module: "celery" });

  assert.strictEqual(listenAddress(worker, undefined), undefined);
  assert.strictEqual(listenAddress(launch(), undefined), undefined);
  assert.strictEqual(listenAddress(launch({ module_args: ["shop.main:api", "--port", "http"] }), 8000), undefined);
});

test("the address is written as a URL a browser opens", () => {
  assert.strictEqual(baseUrl({ host: "127.0.0.1", port: 8000 }), "http://127.0.0.1:8000");
  assert.strictEqual(baseUrl({ host: "::1", port: 8000 }), "http://[::1]:8000");
});

test("the debug configuration starts the module the command would start", () => {
  const configuration = debugConfiguration(
    launch({ env_file: ".env", module_args: ["shop.main:api", "--port", "9000"] }),
    "/work/shop/.venv/bin/python",
  );

  assert.deepStrictEqual(configuration, {
    type: "debugpy",
    request: "launch",
    name: "Spakky: shop",
    module: "uvicorn",
    args: ["shop.main:api", "--port", "9000"],
    cwd: "/work/shop",
    console: "integratedTerminal",
    justMyCode: true,
    spakkyProject: "/work/shop",
    envFile: ".env",
    python: "/work/shop/.venv/bin/python",
  });
});

test("the debug configuration leaves out the env file and the interpreter when there is none", () => {
  const configuration = debugConfiguration(launch({ project: null }));

  assert.strictEqual(configuration.name, "Spakky: shop.main:api");
  assert.ok(!("envFile" in configuration));
  assert.ok(!("python" in configuration));
  assert.ok(!("env" in configuration));
});

test("the debug configuration adds the variables the Dashboard turns on for the hovers", () => {
  const configuration = debugConfiguration(launch({}), undefined, { SPAKKY_FASTAPI_ACTUATOR_PODS_ENABLED: "true" });

  assert.deepStrictEqual(configuration.env, { SPAKKY_FASTAPI_ACTUATOR_PODS_ENABLED: "true" });
});

test("the hover variables are added only when the application listens on this computer", () => {
  const env = { SPAKKY_FASTAPI_ACTUATOR_PODS_ENABLED: "true" };

  assert.deepStrictEqual(liveHoverEnv(launch({ module_args: ["shop.main:api", "--host", "localhost"] }), env), env);
  assert.deepStrictEqual(liveHoverEnv(launch({ module_args: ["shop.main:api", "--host=::1"] }), env), env);
});

test("without --host the hover variables keep uvicorn on this computer, whatever UVICORN_HOST the .env sets", () => {
  const env = { SPAKKY_FASTAPI_ACTUATOR_PODS_ENABLED: "true" };

  assert.deepStrictEqual(liveHoverEnv(launch(), env), { ...env, UVICORN_HOST: "127.0.0.1" });
});

test("an application that opens no port gets the hover variables as they are", () => {
  const env = { SPAKKY_FASTAPI_ACTUATOR_PODS_ENABLED: "true" };

  assert.deepStrictEqual(liveHoverEnv(launch({ run: { kind: "worker", target: "shop.main:app" } }), env), env);
});

test("an application that listens on the network gets no hover variables, so its pods and routes stay closed", () => {
  const env = { SPAKKY_FASTAPI_ACTUATOR_PODS_ENABLED: "true" };

  assert.strictEqual(liveHoverEnv(launch({ module_args: ["shop.main:api", "--host", "0.0.0.0"] }), env), undefined);
  assert.strictEqual(liveHoverEnv(launch({ module_args: ["shop.main:api", "--host=::"] }), env), undefined);
  assert.strictEqual(liveHoverEnv(launch({ module_args: ["shop.main:api", "--host", "192.168.0.10"] }), env), undefined);
});

test("a manifest is a Spakky project when it has a tool.spakky table", () => {
  assert.ok(isSpakkyProject('[project]\nname = "shop"\n\n[tool.spakky]\npackage = "shop"\n'));
  assert.ok(isSpakkyProject('[tool.spakky.run]\nkind = "asgi"\n'));
  assert.ok(!isSpakkyProject('[project]\ndependencies = ["spakky"]\n'));
  assert.ok(!isSpakkyProject('# [tool.spakky]\n[tool.spakky-extra]\n'));
});

test("a project without [tool.spakky.run] has nothing to start", () => {
  // `spakky info --json` always writes the object; without the table both values are null.
  const without = { ...project([]), run: { kind: null, target: null } };
  const half = { ...project([]), run: { kind: "asgi", target: null } };

  assert.deepStrictEqual(configuredRun(project([])), { kind: "asgi", target: "shop.main:api" });
  assert.strictEqual(configuredRun(without), undefined);
  assert.strictEqual(configuredRun(half), undefined);
});

test("the running apps the server reads are the ones that run and listen", () => {
  const listening = next(STARTING, { type: "listening" });
  const worker = next(next(STOPPED, { type: "start", watch: false, debug: false }), { type: "started", listens: false });
  const failed = next(listening, { type: "exit", code: 1, requested: false });

  const params = runningApps(
    [
      ["/work/shop", listening],
      ["/work/starting", STARTING],
      ["/work/worker", worker],
      ["/work/failed", failed],
      ["/work/stopped", STOPPED],
    ],
    (directory) => `file://${directory}`,
  );

  assert.deepStrictEqual(params, { apps: [{ folder: "file:///work/shop", url: "http://127.0.0.1:8000" }] });
});

test("no application runs: the server is told an empty list", () => {
  assert.deepStrictEqual(runningApps([], (directory) => directory), { apps: [] });
});
