#!/usr/bin/env node
// Stands in for `uv` in the extension's own tests and pictures, so they need no network and
// no Python. It does to `pyproject.toml` what `uv add` and `uv remove` do, and for `uv run
// uvicorn` it listens on the port, which is all the editor looks at. When the environment turns
// on the actuator's `pods` and `mappings`, as the Dashboard's task does, it answers them with
// what the project of the tests (`spakky init --template web`) would report.
//
// SPAKKY_FAKE_UV_CONTROL names a JSON file `{"delayMs": number, "fail": boolean, "exit": number}`
// that a test writes to make `uv add` slow, make it fail, or make `uv run` end with a code.
const fs = require("fs");
const http = require("http");
const path = require("path");

const MANIFEST = "pyproject.toml";
const LOCK = "uv.lock";
const LOCKED_VERSION = "16.0.0";
const DEFAULT_PORT = 8000;
const [command, ...rest] = process.argv.slice(2);

function control() {
  try {
    return JSON.parse(fs.readFileSync(process.env.SPAKKY_FAKE_UV_CONTROL, "utf8"));
  } catch {
    return {};
  }
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function say(line) {
  process.stderr.write(`${line}\n`);
}

/** The lines of the array `key = [ ... ]`, as `[first, last]` line indexes; a one-line array is opened up. */
function arrayOf(lines, key, table) {
  let from = 0;
  if (table) {
    from = lines.indexOf(`[${table}]`);
    if (from < 0) {
      lines.push("", `[${table}]`, `${key} = [`, "]");
      return [lines.length - 2, lines.length - 1];
    }
  }
  let first = lines.findIndex((line, index) => index >= from && line.startsWith(`${key} = [`));
  if (first < 0) {
    lines.splice(from + 1, 0, `${key} = [`, "]");
    first = from + 1;
  }
  if (lines[first].trim().endsWith("]")) {
    const items = lines[first].slice(lines[first].indexOf("[") + 1, lines[first].lastIndexOf("]"));
    const entries = items.split(",").map((item) => item.trim()).filter(Boolean);
    lines.splice(first, 1, `${key} = [`, ...entries.map((item) => `    ${item},`), "]");
  }
  const last = lines.findIndex((line, index) => index > first && line.trim() === "]");
  return [first, last];
}

function nameOf(entry) {
  return entry.trim().replace(/^"|",?$/g, "").split(/[<>=!~\[ ]/)[0];
}

function change(packages, dev, remove) {
  const lines = fs.readFileSync(MANIFEST, "utf8").split("\n");
  const [first, last] = dev ? arrayOf(lines, "dev", "dependency-groups") : arrayOf(lines, "dependencies");
  const kept = lines.slice(first + 1, last).filter((line) => !packages.some((name) => nameOf(line) === nameOf(name)));
  const added = remove ? [] : packages.map((name) => `    "${name}",`);
  lines.splice(first + 1, last - first - 1, ...kept, ...added);
  fs.writeFileSync(MANIFEST, lines.join("\n"));
  lock(packages, remove);
}

/** Keeps a `uv.lock` that is there in step: an entry per added package, none for a removed one. */
function lock(packages, remove) {
  if (!fs.existsSync(LOCK)) {
    return;
  }
  const names = packages.map(nameOf);
  const entries = fs
    .readFileSync(LOCK, "utf8")
    .split(/\n(?=\[\[package\]\])/)
    .filter((entry) => !names.some((name) => entry.includes(`name = "${name}"`)));
  if (!remove) {
    entries.push(...names.map((name) => `[[package]]\nname = "${name}"\nversion = "${LOCKED_VERSION}"\n`));
  }
  fs.writeFileSync(LOCK, entries.map((entry) => entry.trimEnd()).join("\n\n") + "\n");
}

async function install(packages, dev, remove) {
  const { delayMs = 0, fail = false } = control();
  say(`Using CPython 3.12.7`);
  say(`Creating virtual environment at: .venv`);
  await sleep(delayMs / 2);
  if (fail) {
    say(`  × No solution found when resolving dependencies:`);
    say(`  ╰─▶ Because ${packages[0]} was not found in the package registry, the requirements are unsatisfiable.`);
    process.exit(1);
  }
  change(packages, dev, remove);
  say(`Resolved ${packages.length * 7 + 3} packages in 412ms`);
  await sleep(delayMs / 2);
  for (const name of packages) {
    say(` ${remove ? "-" : "+"} ${name}`);
  }
  say(`${remove ? "Uninstalled" : "Installed"} ${packages.length} packages in 96ms`);
}

function valueOf(args, flag) {
  const at = args.indexOf(flag);
  return at >= 0 ? args[at + 1] : undefined;
}

const GREETING_CONTROLLER = "shop.interfaces.http.greeting_controller";
const GREET_USE_CASE = "shop.application.usecases.greet_use_case";

/** What `spakky-fastapi` answers on `/actuator/pods` and `/actuator/mappings` when they are on. */
function actuator(url) {
  if (url === "/actuator/pods" && process.env.SPAKKY_FASTAPI_ACTUATOR_PODS_ENABLED === "true") {
    const pod = (name, module, qualname, elapsed, dependencies) => ({
      name, module, qualname, scope: "singleton", instantiated: true,
      elapsed_seconds: elapsed, instantiation_count: 1, dependencies,
    });
    return {
      pods: [
        pod("greet_use_case", GREET_USE_CASE, "GreetUseCase", 0.0004, []),
        pod("greeting_controller", GREETING_CONTROLLER, "GreetingController", 0.0021, [
          { parameter: "greet", pods: ["greet_use_case"] },
        ]),
      ],
    };
  }
  if (url === "/actuator/mappings" && process.env.SPAKKY_FASTAPI_ACTUATOR_MAPPINGS_ENABLED === "true") {
    return {
      mappings: [
        {
          kind: "http", path: "/greetings/{name}", methods: ["GET"], name: "Greet",
          handler: { module: GREETING_CONTROLLER, qualname: "GreetingController.greet", file: null, line: null },
          metrics: [{ method: "GET", requests: 2, server_errors: 0, average_seconds: 0.0031, max_seconds: 0.0042 }],
        },
      ],
    };
  }
  return undefined;
}

function serve(args) {
  const port = Number(valueOf(args, "--port") ?? DEFAULT_PORT);
  // The editor connects to see whether the port answers, and the language server reads the actuator.
  const server = http.createServer((request, response) => {
    const body = actuator(request.url);
    if (body) {
      response.writeHead(200, { "content-type": "application/json" });
      response.end(JSON.stringify(body));
    } else if (request.url.startsWith("/actuator/")) {
      response.writeHead(404);
      response.end();
    } else {
      response.end("ok");
    }
  });
  server.listen(port, "127.0.0.1", () => {
    console.log(`INFO:     Started server process [${process.pid}]`);
    console.log(`INFO:     Uvicorn running on http://127.0.0.1:${port} (Press CTRL+C to quit)`);
  });
  server.on("error", (error) => {
    console.error(`ERROR:    ${error.message}`);
    process.exit(1);
  });
  for (const signal of ["SIGINT", "SIGTERM"]) {
    process.on(signal, () => {
      console.log("INFO:     Shutting down");
      server.close(() => process.exit(0));
    });
  }
}

async function main() {
  if (command === "--version") {
    console.log("uv 0.0.0 (stand-in of the extension's tests)");
  } else if (command === "add" || command === "remove") {
    const dev = rest.includes("--dev");
    await install(rest.filter((argument) => !argument.startsWith("--")), dev, command === "remove");
  } else if (command === "run") {
    const program = rest.filter((argument) => !argument.startsWith("--"))[valueOf(rest, "--env-file") ? 1 : 0];
    if (control().exit) {
      console.error(`ERROR:    Application startup failed. Exiting.`);
      process.exit(control().exit);
    } else if (program === "uvicorn") {
      serve(rest);
    } else if (program === "pytest") {
      console.log(`collected 2 items\n\ntests${path.sep}test_greet_use_case.py ..\n\n2 passed in 0.01s`);
    }
    // Any other program (ruff, the project's own module) has nothing to do here.
  }
}

main().catch((error) => {
  console.error(String(error));
  process.exit(1);
});
