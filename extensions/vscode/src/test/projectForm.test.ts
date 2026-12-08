import * as assert from "node:assert";
import { test } from "node:test";
import { fileRows, formModel, formProblem, preview, readFormValues } from "../projectForm";
import { CATALOG } from "./fixtures";

const VALUES = { name: "shop", package: "", template: "web", plugins: ["redis"], python: "", docker: false };

test("templates carry the program their run kind starts", () => {
  const model = formModel(CATALOG);

  assert.deepStrictEqual(
    model.templates.map((template) => [template.name, template.runKind, template.runProgram, template.plugins]),
    [
      ["web", "asgi", "uvicorn", ["fastapi"]],
      ["minimal", "module", "python", []],
      // A run kind the catalog does not describe is shown by its own name.
      ["odd", "wsgi", "wsgi", []],
    ],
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
  assert.deepStrictEqual(shown.dependencies, ["spakky", "spakky-fastapi"]);
  assert.deepStrictEqual(shown.devDependencies, ["pytest"]);
  assert.strictEqual(shown.files[0].name, "src/shop");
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
