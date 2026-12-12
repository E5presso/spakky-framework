import * as assert from "assert";
import * as fs from "fs";
import * as net from "net";
import * as path from "path";
import * as vscode from "vscode";
import type { SpakkyExtension } from "../extension";
import type { ViewRow } from "../views";

const WAIT_MS = 30_000;
const POLL_MS = 100;

async function until<T>(read: () => T | undefined | false | Promise<T | undefined | false>, what: string): Promise<T> {
  const deadline = Date.now() + WAIT_MS;
  while (Date.now() < deadline) {
    const value = await read();
    if (value !== undefined && value !== false) {
      return value;
    }
    await new Promise((resolve) => setTimeout(resolve, POLL_MS));
  }
  throw new Error(`Timed out waiting for ${what}`);
}

function labelOf(row: ViewRow): string {
  return typeof row.label === "string" ? row.label : (row.label?.label ?? "");
}

function find(rows: ViewRow[], context: string): ViewRow {
  const row = rows.find((candidate) => candidate.contextValue === context);
  assert.ok(row, `no row with ${context} among: ${rows.map((candidate) => candidate.contextValue).join(", ")}`);
  return row;
}

function freePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.on("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const { port } = server.address() as net.AddressInfo;
      server.close(() => resolve(port));
    });
  });
}

/** Replaces a function of the editor's API for the time of `work`, as a test double for a dialog. */
async function during<T extends object, K extends keyof T>(target: T, key: K, double: T[K], work: () => Promise<unknown>): Promise<void> {
  const original = target[key];
  target[key] = double;
  try {
    await work();
  } finally {
    target[key] = original;
  }
}

/** An input box that types `value` by itself once it is shown, then presses Enter when its check is done. */
function typingInputBox(value: string, seen: { message?: string }): () => vscode.InputBox {
  return () => {
    const changed = new vscode.EventEmitter<string>();
    const accepted = new vscode.EventEmitter<void>();
    const hidden = new vscode.EventEmitter<void>();
    let message: vscode.InputBox["validationMessage"];
    const box = {
      value: "",
      busy: false,
      onDidChangeValue: changed.event,
      onDidAccept: accepted.event,
      onDidHide: hidden.event,
      get validationMessage() {
        return message;
      },
      set validationMessage(next: vscode.InputBox["validationMessage"]) {
        message = next;
        if (typeof next === "object" && next.severity === vscode.InputBoxValidationSeverity.Info) {
          seen.message = next.message;
          accepted.fire();
        }
      },
      show() {
        box.value = value;
        changed.fire(value);
      },
      hide() {
        hidden.fire();
      },
      dispose() {
        changed.dispose();
        accepted.dispose();
        hidden.dispose();
      },
    };
    return box as unknown as vscode.InputBox;
  };
}

export async function run(): Promise<void> {
  const root = vscode.workspace.workspaceFolders![0].uri.fsPath;
  const extension = vscode.extensions.getExtension("spakky.spakky")!;
  const spakky = (await extension.activate()) as SpakkyExtension;
  const manifest = extension.packageJSON as {
    contributes: { commands: { command: string }[]; menus: Record<string, { command?: string; group?: string }[]> };
  };
  const said: string[] = [];
  const quiet = (async (message: string) => {
    said.push(message);
    return undefined;
  }) as typeof vscode.window.showInformationMessage;

  // Every command of the manifest has a handler.
  const registered = new Set(await vscode.commands.getCommands(true));
  const unregistered = manifest.contributes.commands.map((item) => item.command).filter((command) => !registered.has(command));
  assert.deepStrictEqual(unregistered, []);

  // The project is found and described by `spakky info`.
  await until(() => spakky.projects.state === "some", "the projects");
  // The copy of the project in a linked worktree is not a second project.
  assert.deepStrictEqual(spakky.projects.projects.map((found) => found.directory), [root]);
  const [project] = spakky.projects.projects;
  assert.strictEqual(project.name, "shop");
  assert.strictEqual(project.directory, root);
  const [projectRow] = spakky.dashboard.getChildren();
  assert.strictEqual(labelOf(projectRow), "shop");
  assert.deepStrictEqual(
    projectRow.children.map((row) => row.contextValue).filter(Boolean),
    ["spakky.app.stopped", "spakky.check", "spakky.tests", "spakky.image"],
  );
  // What the project is built on is said beside its name, and with the plugins in its tooltip.
  assert.strictEqual(projectRow.description, "Python 3.12 · Spakky 16.0.0");
  const built = (projectRow.tooltip as vscode.MarkdownString).value;
  assert.ok(built.includes("Plugins: fastapi, sqlalchemy"), built);
  assert.ok(built.includes("Python 3.12: Pinned by .python-version"), built);
  assert.strictEqual(labelOf(find(projectRow.children, "spakky.app.stopped")), "shop.main:api");

  // The explorer's submenu has one command per kind of `spakky generate`, in the layer the catalog names.
  const kinds = spakky.projects.catalog!.generate;
  const layers = new Map(
    manifest.contributes.menus["spakky.new"].map((item) => [
      item.command!.replace("spakky.generate.", ""),
      item.group!.replace(/^\d+_|@\d+$/g, ""),
    ]),
  );
  assert.deepStrictEqual(
    [...layers].sort(),
    kinds.map((kind): [string, string] => [kind.name, kind.category]).sort(),
  );

  // Endpoints: the routes of `spakky routes`, by kind, and the filter.
  const groups = () => spakky.endpoints.getChildren();
  assert.deepStrictEqual(
    groups().map((group) => `${labelOf(group)} ${group.description}`),
    ["HTTP 9", "WebSocket 1", "Events 1", "Tasks 1", "Schedules 1"],
  );
  // The routes of the actuator are below the project's own, under the plugin that registers them.
  const provided = groups()[0].children[groups()[0].children.length - 1];
  assert.strictEqual(`${labelOf(provided)} ${provided.description}`, "Provided by spakky-fastapi 4");
  assert.ok(provided.children.every((row) => labelOf(row).startsWith("/actuator/") && `${row.description}`.startsWith("GET")));
  // The path is the label, so the paths of a group start in one column; the method leads the words after it.
  const described = (words: string) => groups()[0].children.find((row) => `${labelOf(row)} ${row.description}` === words);
  const place = described("/orders POST · place");
  assert.ok(place, "POST /orders missing");
  for (const words of ["/orders/{order_id} PUT · replace", "/orders/{order_id} PATCH · amend", "/orders/{order_id} HEAD · exists", "/orders OPTIONS · allowed"]) {
    assert.ok(described(words), `${words} missing`);
  }
  assert.ok((place.tooltip as vscode.MarkdownString).value.includes("OrderController.place"));
  assert.strictEqual(place.contextValue, "spakky.route.path");
  assert.strictEqual((place.command?.arguments?.[0] as vscode.Uri).fsPath, path.join(root, "src/shop/interfaces/http/order_controller.py"));
  spakky.filterEndpoints("orders post");
  assert.deepStrictEqual(
    groups().flatMap((group) => group.children.map((row) => `${labelOf(row)} ${row.description}`)),
    ["/orders POST · place"],
  );
  await vscode.commands.executeCommand("spakky.clearEndpointFilter");
  assert.strictEqual(groups().length, 5);

  // Plugins: what the project has, and adding and removing one through `spakky add` and `spakky remove`.
  const pluginNames = (context: string) =>
    spakky.plugins
      .rows()
      .filter((row) => row.contextValue === context)
      .map(labelOf);
  // `acme-notes` is in no plugin list: it was found in the project's environment.
  assert.deepStrictEqual(pluginNames("spakky.plugin.installed"), ["fastapi", "sqlalchemy", "acme-notes", "data", "domain"]);
  const notes = spakky.plugins.rows().find((row) => labelOf(row) === "acme-notes");
  assert.strictEqual(notes?.description, "0.3.0 · community");
  assert.ok((notes.tooltip as vscode.MarkdownString).value.includes("the Spakky project has not verified it"));
  // The list was read from the file the fixture wrote, which the row of what can be added says.
  const available = spakky.plugins.rows().find((row) => row.contextValue === "spakky.plugins.available");
  const source = (available?.tooltip as vscode.MarkdownString).value;
  assert.ok(source.includes(`The plugin list was downloaded from ${process.env.SPAKKY_CATALOG_URL}.`), source);
  assert.ok(pluginNames("spakky.plugin.transitive").includes("event"));
  const redis = spakky.plugins.rows().find((row) => row.contextValue === "spakky.plugin.available" && labelOf(row) === "redis");
  assert.ok(redis, "redis is not offered");
  await during(vscode.window, "showInformationMessage", quiet, async () => {
    await vscode.commands.executeCommand("spakky.addPlugin", redis);
    await until(() => pluginNames("spakky.plugin.installed").includes("redis"), "redis among the installed plugins");
    assert.ok(fs.readFileSync(path.join(root, "pyproject.toml"), "utf8").includes('"spakky-redis"'));
    assert.ok(said.some((message) => message.includes("Added spakky-redis, spakky-cache.")), said.join(" | "));

    // A community plugin is marked in the list, and adding it says once that nobody verified it.
    const mongodb = spakky.plugins.rows().find((row) => row.contextValue === "spakky.plugin.available" && labelOf(row) === "mongodb");
    assert.ok(mongodb && `${mongodb.description}`.startsWith("community · "), `${mongodb?.description}`);
    const warned: string[] = [];
    const warn = (async (message: string) => {
      warned.push(message);
      return undefined;
    }) as typeof vscode.window.showWarningMessage;
    await during(vscode.window, "showWarningMessage", warn, async () => {
      await vscode.commands.executeCommand("spakky.addPlugin", mongodb);
      await until(() => pluginNames("spakky.plugin.installed").includes("mongodb"), "mongodb among the installed plugins");
      await until(() => warned.length > 0, "the notice about the community plugin");
    });
    assert.deepStrictEqual(warned, ["Spakky: spakky-mongodb is a community plugin. The Spakky project has not verified it."]);

    const installed = spakky.plugins.rows().find((row) => row.contextValue === "spakky.plugin.installed" && labelOf(row) === "sqlalchemy");
    const confirm = (async () => "Remove") as unknown as typeof vscode.window.showWarningMessage;
    await during(vscode.window, "showWarningMessage", confirm, () =>
      Promise.resolve(vscode.commands.executeCommand("spakky.removePlugin", installed)),
    );
    await until(() => !pluginNames("spakky.plugin.installed").includes("sqlalchemy"), "sqlalchemy removed");
    const removal = said.find((message) => message.includes("Removed spakky-sqlalchemy, aiosqlite."));
    assert.ok(removal, said.join(" | "));
    // The core package the plugin came with stays, and the imports are the user's to delete.
    assert.ok(removal.includes("Kept the core packages it came with: spakky-data, spakky-domain."), removal);
    assert.ok(removal.includes("Imports of spakky.plugins.sqlalchemy in your source are not removed"), removal);
  });

  // Generate: the folder that was clicked is where the class goes, and the class opens.
  const seen: { message?: string } = {};
  const folder = vscode.Uri.file(path.join(root, "src", "shop", "domain"));
  await during(vscode.window, "showInformationMessage", quiet, () =>
    during(vscode.window, "createInputBox", typingInputBox("Order", seen), () =>
      Promise.resolve(vscode.commands.executeCommand("spakky.generate.entity", folder)),
    ),
  );
  assert.ok(seen.message?.startsWith("Creates Order: "), seen.message);
  const written = vscode.window.activeTextEditor?.document;
  assert.strictEqual(written?.uri.fsPath, path.join(root, "src", "shop", "domain", "order.py"));
  assert.ok(written.getText().includes("class Order("), written.getText());

  // Check: the summary of `spakky check` is shown on the project's row.
  await during(vscode.window, "showInformationMessage", quiet, () =>
    Promise.resolve(vscode.commands.executeCommand("spakky.check", projectRow)),
  );
  const checked = find(spakky.dashboard.getChildren()[0].children, "spakky.check");
  assert.ok(String(checked.description).startsWith("No problems in "), String(checked.description));

  // Run: the application is started as a task and runs once its port answers; then it is stopped.
  const port = await freePort();
  await vscode.workspace.getConfiguration("spakky").update("run.port", port, vscode.ConfigurationTarget.Workspace);
  const application = () => spakky.dashboard.getChildren()[0].children.find((row) => row.contextValue?.startsWith("spakky.app."))!;
  await vscode.commands.executeCommand("spakky.run", application());
  await until(() => spakky.runner.status(root).state === "running", "the application to run");
  assert.strictEqual(spakky.runner.status(root).url, `http://127.0.0.1:${port}`);
  assert.strictEqual(application().contextValue, "spakky.app.running");
  assert.strictEqual(application().description, "Running · asgi");
  // Live hover: the task turned on the actuator's pods and mappings, and the hovers read them.
  const controller = vscode.Uri.file(path.join(root, "src", "shop", "interfaces", "http", "greeting_controller.py"));
  const controllerText = (await vscode.workspace.openTextDocument(controller)).getText().split("\n");
  const hoverAt = async (text: string, character: number) => {
    const line = controllerText.findIndex((candidate) => candidate.includes(text));
    const hovers = await vscode.commands.executeCommand<vscode.Hover[]>(
      "vscode.executeHoverProvider",
      controller,
      new vscode.Position(line, character),
    );
    return hovers
      .flatMap((hover) => hover.contents)
      .map((content) => (typeof content === "string" ? content : content.value))
      .join("\n");
  };
  const onClass = await until(async () => {
    const text = await hoverAt("class GreetingController", 6);
    return text.includes("Running application") && text;
  }, "the live part of the hover on the controller");
  assert.ok(onClass.includes("Created in 2.1 ms."), onClass);
  assert.ok(onClass.includes("- `greet` ← **GreetUseCase**"), onClass);
  const onRoute = await hoverAt('@get("/{name}")', 5);
  assert.ok(onRoute.includes("Served at GET `/greetings/{name}`."), onRoute);
  assert.ok(onRoute.includes("- GET: 2 requests, 0 server errors (5xx), average 3.1 ms, max 4.2 ms"), onRoute);
  const address = find(spakky.dashboard.getChildren()[0].children, "spakky.app.address");
  assert.strictEqual(labelOf(address), `http://127.0.0.1:${port}`);
  assert.strictEqual(address.command?.command, "vscode.open");
  const orders = spakky.endpoints.getChildren()[0].children.find((row) => `${labelOf(row)} ${row.description}`.startsWith("/orders GET"));
  assert.strictEqual(orders?.contextValue, "spakky.route.browser.request.path");
  await vscode.commands.executeCommand("spakky.copyRouteCurl", orders);
  assert.strictEqual(await vscode.env.clipboard.readText(), `curl -i 'http://127.0.0.1:${port}/orders'`);
  await vscode.commands.executeCommand("spakky.stop", application());
  assert.strictEqual(spakky.runner.status(root).state, "stopped");
  assert.strictEqual(application().contextValue, "spakky.app.stopped");
  await until(async () => !(await hoverAt("class GreetingController", 6)).includes("Running application"), "the hover without its live part");

  // New project: the page is drawn from the catalog, previews with a dry run, and creates.
  const scratch = process.env.SPAKKY_TEST_SCRATCH!;
  const values = { name: "ledger", package: "", template: "cli", plugins: ["logging"], python: "", docker: true };
  await vscode.commands.executeCommand("spakky.newProject");
  await until(() => spakky.newProject.lastMessage?.type === "catalog", "the catalog on the page");
  spakky.newProject.fill(values, scratch);
  await spakky.newProject.handle({ type: "plan", turn: 1, values });
  const plan = spakky.newProject.lastMessage as { type: string; preview?: { directory: string; dependencies: { name: string }[]; contents: Record<string, string> } };
  assert.strictEqual(plan.type, "plan");
  assert.strictEqual(plan.preview?.directory, path.join(scratch, "ledger"));
  const planned = plan.preview.dependencies.map((dependency) => dependency.name);
  assert.ok(planned.includes("spakky-typer"), planned.join(", "));
  // The preview carries the text of the files the command would write.
  assert.ok(plan.preview.contents["pyproject.toml"].includes('name = "'), "pyproject.toml is not in the preview");
  assert.ok(!fs.existsSync(path.join(scratch, "ledger")), "the preview wrote the project");

  // The event template: the page is told which class an event reaches, and the preview has the handler.
  const catalogMessage = spakky.newProject.catalogModel;
  const eventTemplate = catalogMessage?.templates.find((template) => template.name === "event");
  assert.deepStrictEqual(
    [eventTemplate?.steps, eventTemplate?.eventDriven, eventTemplate?.plugins],
    [["UseCase", "EventHandler"], ["EventHandler"], ["mediator", "fastapi"]],
  );
  const eventValues = { ...values, name: "orders", template: "event", plugins: [] };
  await spakky.newProject.handle({ type: "plan", turn: 2, values: eventValues });
  const eventPlan = spakky.newProject.lastMessage as typeof plan;
  assert.strictEqual(eventPlan.type, "plan");
  const handler = eventPlan.preview?.contents["src/orders/application/handlers/order_placed_handler.py"];
  assert.ok(handler?.includes("@on_event(OrderPlaced)"), handler);
  assert.ok(eventPlan.preview?.dependencies.some((dependency) => dependency.name === "spakky-mediator"));

  await spakky.newProject.handle({ type: "plan", turn: 2, values: { ...values, name: "--force" } });
  assert.deepStrictEqual(
    { type: spakky.newProject.lastMessage?.type, field: spakky.newProject.lastMessage?.field },
    { type: "planError", field: "name" },
  );
  await spakky.newProject.handle({ type: "plan", turn: 3, values: { ...values, python: "2.7" } });
  assert.strictEqual(spakky.newProject.lastMessage?.type, "planError");
  // The words are the command's own.
  assert.ok(String(spakky.newProject.lastMessage?.message).includes("2.7"), String(spakky.newProject.lastMessage?.message));

  await spakky.newProject.handle({ type: "create", values });
  assert.strictEqual(spakky.newProject.lastMessage?.type, "created");
  assert.ok(fs.existsSync(path.join(scratch, "ledger", "Dockerfile")));
  assert.ok(fs.readFileSync(path.join(scratch, "ledger", "pyproject.toml"), "utf8").includes('"spakky-typer"'));
  const opened: string[] = [];
  spakky.newProject.open = async (how, directory) => {
    opened.push(`${how} ${directory}`);
  };
  await spakky.newProject.handle({ type: "open", how: "add" });
  await spakky.newProject.handle({ type: "open", how: "elsewhere" });
  assert.deepStrictEqual(opened, [`add ${path.join(scratch, "ledger")}`]);
  // A next step of a project that is not in the workspace opens it first and waits for it.
  await spakky.newProject.handle({ type: "next", step: "plugins" });
  await spakky.newProject.handle({ type: "next", step: "format-the-disk" });
  assert.deepStrictEqual(opened.slice(1), [`add ${path.join(scratch, "ledger")}`]);

  // A failure of `uv` is reported in the command's words.
  fs.writeFileSync(process.env.SPAKKY_FAKE_UV_CONTROL!, JSON.stringify({ fail: true }));
  await spakky.newProject.handle({ type: "create", values: { ...values, name: "broken" } });
  assert.strictEqual(spakky.newProject.lastMessage?.type, "failed");
  assert.ok(String(spakky.newProject.lastMessage?.message).includes("uv add"), String(spakky.newProject.lastMessage?.message));
  assert.ok(!fs.existsSync(path.join(scratch, "broken")), "the failed project was left behind");
}
