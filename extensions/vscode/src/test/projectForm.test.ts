import * as assert from "node:assert";
import { afterEach, test } from "node:test";
import { fileRows, formModel, formProblem, preview, readFormValues, stereotypesOf } from "../projectForm";
import { CATALOG, plugin } from "./fixtures";
import { setLanguage } from "../text";

afterEach(() => setLanguage("en"));

const VALUES = { name: "shop", package: "", template: "web", plugins: ["redis"], python: "", docker: false };

test("templates carry the words of the catalog, and its older words when it has no newer ones", () => {
  const model = formModel(CATALOG);

  assert.deepStrictEqual(
    model.templates.map((template) => [template.name, template.title, template.example, template.runSummary, template.plugins]),
    [
      ["web", "HTTP API with FastAPI", "Starts with one controller.", "Served by uvicorn", ["fastapi"]],
      // A catalog without a title, an example or a summary: the descriptions stand in.
      ["minimal", "Container only", "", "Module", []],
      // A run kind the catalog does not describe is shown by its own name.
      ["odd", "Unknown kind", "", "wsgi", []],
    ],
  );
});

test("the picture of a template is drawn from the decorators its example names", () => {
  assert.deepStrictEqual(stereotypesOf("One @ApiController and one @UseCase."), ["ApiController", "UseCase"]);
  assert.deepStrictEqual(stereotypesOf("One @UseCase resolved from the container, and one more @UseCase."), ["UseCase"]);
  assert.deepStrictEqual(stereotypesOf("Starts with one controller."), []);
});

test("a category has the tone of its place, and a template the tone of its first plugin", () => {
  const model = formModel(CATALOG);

  assert.deepStrictEqual(model.groups.map((group) => [group.category, group.title, group.tone]), [["web", "Web", 0], ["data", "Data", 1]]);
  assert.deepStrictEqual(model.templates.map((template) => template.tone), [0, undefined, undefined]);
});

test("the words of the catalog are shown in Korean when the editor is, and in English where there is no Korean", () => {
  setLanguage("ko");

  const model = formModel(CATALOG);

  assert.deepStrictEqual(
    model.templates.map((template) => [template.title, template.runSummary]),
    [
      ["FastAPI로 만드는 HTTP API", "uvicorn으로 실행"],
      ["Container only", "Module"],
      ["Unknown kind", "wsgi"],
    ],
  );
  assert.strictEqual(model.groups[0].plugins[0].description, "fastapi 지원");
  assert.deepStrictEqual(model.groups.map((group) => group.title), ["웹", "데이터"]);
});

test("the picture of a template is the same in every language: the English sentence is read", () => {
  const korean = { ...CATALOG.templates[0], example: { en: "One @ApiController and one @UseCase.", ko: "@ApiController 하나와 @UseCase 하나." } };
  setLanguage("ko");

  const model = formModel({ ...CATALOG, templates: [korean] });

  assert.deepStrictEqual(model.templates[0].steps, ["ApiController", "UseCase"]);
  assert.strictEqual(model.templates[0].example, "@ApiController 하나와 @UseCase 하나.");
});

test("a class the catalog says an event reaches is marked in the picture of the template", () => {
  const event = {
    name: "event",
    description: { en: "Events" },
    example: { en: "One @UseCase that publishes an event and the @EventHandler that receives it." },
    event_driven: ["EventHandler"],
    icon: "broadcast",
    plugins: ["fastapi"],
    run: { kind: "asgi", target: "{package}.main:api" },
  };

  const model = formModel({ ...CATALOG, templates: [...CATALOG.templates, event] });

  assert.deepStrictEqual(
    model.templates.map((template) => [template.name, template.steps, template.eventDriven]),
    [
      ["web", [], []],
      ["minimal", [], []],
      ["odd", [], []],
      ["event", ["UseCase", "EventHandler"], ["EventHandler"]],
    ],
  );
});

test("a community plugin is marked as one", () => {
  const model = formModel({ ...CATALOG, plugins: [...CATALOG.plugins, plugin("mongodb", "data", { publisher: "community" })] });

  assert.deepStrictEqual(
    model.groups[1].plugins.map((choice) => [choice.name, choice.community]),
    [["sqlalchemy", false], ["redis", false], ["mongodb", true]],
  );
});

test("plugins are grouped by category in the order of the catalog, without the core packages", () => {
  const model = formModel(CATALOG);

  assert.deepStrictEqual(
    model.groups.map((group) => [group.category, group.plugins.map((plugin) => plugin.name)]),
    [
      ["web", ["fastapi", "grpc"]],
      ["data", ["sqlalchemy", "redis"]],
    ],
  );
  assert.strictEqual(model.groups[1].plugins[1].needsService, "redis");
  assert.strictEqual(model.groups[1].plugins[0].needsService, undefined);
  assert.strictEqual(model.groups[1].plugins[1].package, "spakky-redis");
});

test("files become a tree with folders first and single-child folders joined", () => {
  const rows = fileRows(["pyproject.toml", "src/shop/main.py", "src/shop/__init__.py", "src/shop/orders/use_case.py", "tests/test_main.py", ".env.example"]);

  assert.deepStrictEqual(
    rows.map((row) => `${"  ".repeat(row.depth)}${row.name}${row.folder ? "/" : ""}`),
    [
      "src/shop/",
      "  orders/",
      "    use_case.py",
      "  __init__.py",
      "  main.py",
      "tests/",
      "  test_main.py",
      ".env.example",
      "pyproject.toml",
    ],
  );
});

test("the preview is what the dry run reported", () => {
  const shown = preview({
    project: "shop",
    package: "shop",
    template: "web",
    plugins: ["fastapi"],
    core: [],
    python: "3.12",
    directory: "/work/shop",
    run: { kind: "asgi", target: "shop.main:api" },
    synced: false,
    files: ["pyproject.toml", "src/shop/main.py"],
    dry_run: true,
    dependencies: ["spakky", "spakky-fastapi"],
    dev_dependencies: ["pytest"],
  });

  assert.strictEqual(shown.run, "asgi · shop.main:api");
  assert.strictEqual(shown.fileCount, 2);
  assert.deepStrictEqual(shown.dependencies, [{ name: "spakky" }, { name: "spakky-fastapi" }]);
  assert.deepStrictEqual(shown.devDependencies, [{ name: "pytest" }]);
  assert.strictEqual(shown.files[0].name, "src/shop");
  assert.strictEqual(shown.files[1].path, "src/shop/main.py");
  assert.strictEqual(shown.markerCount, 0);
  assert.deepStrictEqual(shown.contents, {});
  assert.strictEqual(shown.entry, undefined);
});

test("the preview carries the text of the files, opens the entry module and tints the plugins", () => {
  const shown = preview(
    {
      project: "shop",
      package: "shop",
      template: "web",
      plugins: ["fastapi", "redis"],
      core: [],
      python: "3.12",
      directory: "/work/shop",
      run: { kind: "asgi", target: "shop.main:api" },
      synced: false,
      files: ["pyproject.toml", "src/shop/main.py"],
      dry_run: true,
      dependencies: ["spakky", "spakky-fastapi", "spakky-redis", "spakky-data"],
      dev_dependencies: ["pytest"],
      contents: [
        { path: "pyproject.toml", content: "[project]\n" },
        { path: "src/shop/main.py", content: "api = 1\n" },
      ],
    },
    CATALOG,
  );

  assert.deepStrictEqual(shown.dependencies, [
    { name: "spakky" },
    { name: "spakky-fastapi", tone: 0 },
    { name: "spakky-redis", tone: 1 },
    { name: "spakky-data" },
  ]);
  assert.strictEqual(shown.contents["src/shop/main.py"], "api = 1\n");
  assert.strictEqual(shown.entry, "src/shop/main.py");
  assert.strictEqual(shown.pluginCount, 2);
  assert.strictEqual(shown.template, "web");
});

test("the preview leaves the package markers out of the tree and keeps their folders", () => {
  const shown = preview({
    project: "shop",
    package: "shop",
    template: "web",
    plugins: [],
    core: [],
    python: "3.12",
    directory: "/work/shop",
    run: { kind: "asgi", target: "shop.main:api" },
    synced: false,
    files: ["src/shop/__init__.py", "src/shop/main.py", "src/shop/domain/__init__.py", "tests/__init__.py", "tests/test_main.py"],
    dry_run: true,
    dependencies: [],
    dev_dependencies: [],
  });

  assert.deepStrictEqual(
    shown.files.map((row) => `${"  ".repeat(row.depth)}${row.name}${row.folder ? "/" : ""}`),
    ["src/shop/", "  domain/", "  main.py", "tests/", "  test_main.py"],
  );
  assert.strictEqual(shown.fileCount, 5);
  assert.strictEqual(shown.markerCount, 3);
});

test("values of the form are trimmed and their plugins deduplicated", () => {
  const values = readFormValues({ ...VALUES, name: " shop ", plugins: ["redis", "redis", "grpc"], extra: 1 }, CATALOG);

  assert.deepStrictEqual(values, { ...VALUES, plugins: ["redis", "grpc"] });
});

test("a message that is not the form is refused", () => {
  const refused: unknown[] = [
    null,
    "shop",
    { ...VALUES, name: 3 },
    { ...VALUES, docker: "yes" },
    { ...VALUES, plugins: "redis" },
    { ...VALUES, plugins: [1] },
    { ...VALUES, template: "desktop" },
    { ...VALUES, plugins: ["--force"] },
    { name: "shop" },
  ];

  for (const message of refused) {
    assert.strictEqual(readFormValues(message, CATALOG), undefined, JSON.stringify(message));
  }
});

test("a value that would read as an option or a path is a problem of its field", () => {
  assert.strictEqual(formProblem(VALUES), undefined);
  assert.deepStrictEqual(formProblem({ ...VALUES, name: "" }), { field: "name", problem: "empty" });
  assert.deepStrictEqual(formProblem({ ...VALUES, name: "--force" }), { field: "name", problem: "option" });
  assert.deepStrictEqual(formProblem({ ...VALUES, package: "my shop" }), { field: "package", problem: "separator" });
  assert.deepStrictEqual(formProblem({ ...VALUES, python: "--dir" }), { field: "python", problem: "option" });
});
