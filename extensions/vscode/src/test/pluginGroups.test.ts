import * as assert from "node:assert";
import { test } from "node:test";
import { categoryIcon, categoryTitle, frameworkVersion, pluginSections, versionWarnings } from "../pluginGroups";
import { CATALOG, installed, project } from "./fixtures";

test("packages are sorted into installed and available, by category, plugins before core", () => {
  const sections = pluginSections(
    CATALOG,
    project([installed("spakky-fastapi", "plugin", "16.0.0"), installed("spakky-data", "core", "16.0.0", null)]),
  );

  assert.deepStrictEqual(
    sections.installed.map((category) => [category.category, category.rows.map((row) => row.package.name)]),
    [
      ["web", ["fastapi"]],
      ["core", ["data"]],
    ],
  );
  assert.deepStrictEqual(
    sections.available.map((category) => [category.category, category.rows.map((row) => row.package.name)]),
    [
      ["data", ["sqlalchemy", "redis"]],
      ["web", ["grpc"]],
      ["core", ["domain"]],
    ],
  );
  assert.strictEqual(sections.installedCount, 2);
  assert.strictEqual(sections.availableCount, 4);
});

test("a package that came with another is marked, and its version is the locked one", () => {
  const sections = pluginSections(
    CATALOG,
    project([installed("spakky-fastapi", "plugin", null, ">=16"), installed("spakky-data", "core", "16.0.0", null)]),
  );
  const [fastapi] = sections.installed[0].rows;
  const [data] = sections.installed[1].rows;

  assert.deepStrictEqual([fastapi.version, fastapi.transitive], [">=16", false]);
  assert.deepStrictEqual([data.version, data.transitive], ["16.0.0", true]);
});

test("a command line of another version than the project pins is a warning", () => {
  const warnings = versionWarnings("0.4.0", project([installed("spakky-cli", "tool", "0.3.0")]));

  assert.deepStrictEqual(warnings, [
    { text: "The editor runs spakky {0}, and the project pins spakky-cli {1}.", values: ["0.4.0", "0.3.0"] },
  ]);
});

test("framework packages on different versions are a warning that names the odd ones", () => {
  const warnings = versionWarnings(
    "0.4.0",
    project([
      installed("spakky", "framework", "16.0.0"),
      installed("spakky-fastapi", "plugin", "15.2.0"),
      installed("spakky-data", "core", "16.0.0"),
      installed("pytest", "other", "8.0.0"),
    ]),
  );

  assert.deepStrictEqual(warnings, [
    { text: "Spakky packages are on different versions: spakky {0}, but {1}.", values: ["16.0.0", "spakky-fastapi 15.2.0"] },
  ]);
});

test("versions that go together, or a project without a lock file, give no warning", () => {
  const same = [installed("spakky", "framework", "16.0.0"), installed("spakky-cli", "tool", "0.4.0")];
  const unlocked = [installed("spakky", "framework", null, ">=16"), installed("spakky-cli", "tool", null, ">=0.3")];

  assert.deepStrictEqual(versionWarnings("0.4.0", project(same)), []);
  assert.deepStrictEqual(versionWarnings("0.4.0", project(unlocked, "pyproject.toml")), []);
});

test("the framework version is the locked one, else what the manifest asks for", () => {
  assert.strictEqual(frameworkVersion(project([installed("spakky", "framework", "16.0.0")])), "16.0.0");
  assert.strictEqual(frameworkVersion(project([installed("spakky", "framework", null, ">=16")])), ">=16");
  assert.strictEqual(frameworkVersion(project([])), null);
});

test("a category the editor does not know keeps its own name", () => {
  assert.strictEqual(categoryTitle("data"), "Data");
  assert.strictEqual(categoryTitle("payments"), "payments");
  assert.strictEqual(categoryIcon("payments"), "extensions");
});
