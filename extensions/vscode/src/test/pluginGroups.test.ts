import * as assert from "node:assert";
import { test } from "node:test";
import { afterEach } from "node:test";
import { categoryOf, frameworkVersion, isCommunity, listSource, pluginSections, versionWarnings } from "../pluginGroups";
import { setLanguage } from "../text";
import { CATALOG, installed, plugin, project } from "./fixtures";

afterEach(() => setLanguage("en"));

test("installed packages are one list with the plugins first, available ones are by category", () => {
  const sections = pluginSections(
    CATALOG,
    project([installed("spakky-fastapi", "plugin", "16.0.0"), installed("spakky-data", "core", "16.0.0", null)]),
  );

  assert.deepStrictEqual(
    sections.installed.map((row) => [row.package.category, row.package.name]),
    [
      ["web", "fastapi"],
      ["core", "data"],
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
  const [fastapi, data] = sections.installed;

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

test("a category has the title and icon of the catalog in the display language, and an unlisted one its own name", () => {
  assert.deepStrictEqual(categoryOf(CATALOG, "data"), { title: "Data", icon: "database" });
  assert.deepStrictEqual(categoryOf(CATALOG, "payments"), { title: "payments", icon: "extensions" });
  // A catalog older than its list of categories shows every category by its name.
  assert.deepStrictEqual(categoryOf({ ...CATALOG, categories: undefined }, "data"), { title: "data", icon: "extensions" });
  setLanguage("ko");
  assert.strictEqual(categoryOf(CATALOG, "data").title, "데이터");
});

test("a plugin found only in the project's environment is among what the project has", () => {
  const notes = plugin("notes", "payments", { publisher: "community", source: "installed", version: "0.3.0" });
  const mongodb = plugin("mongodb", "data", { publisher: "community", source: "online" });
  const catalog = { ...CATALOG, plugins: [...CATALOG.plugins, mongodb] };

  const sections = pluginSections(catalog, project([installed("spakky-fastapi", "plugin", "16.0.0")]), [notes, mongodb]);

  assert.deepStrictEqual(
    sections.installed.map((row) => [row.package.name, row.version, isCommunity(row.package)]),
    [
      ["fastapi", "16.0.0", false],
      ["notes", "0.3.0", true],
    ],
  );
  // One the list has too is not there twice, and stays among what can be added.
  const data = sections.available.find((category) => category.category === "data");
  assert.deepStrictEqual(data?.rows.map((row) => row.package.name), ["sqlalchemy", "redis", "mongodb"]);
});

test("the source of the plugin list is said, with the reason when it was not downloaded", () => {
  const url = "https://example.test/plugins.json";

  assert.deepStrictEqual(listSource(CATALOG), [{ text: "The plugin list was downloaded from {0}.", values: [url] }]);
  assert.deepStrictEqual(listSource({ ...CATALOG, list: { source: "cache", url } }), [
    { text: "The plugin list is the copy downloaded earlier from {0}.", values: [url] },
  ]);
  assert.deepStrictEqual(listSource({ ...CATALOG, list: { source: "builtin", url, problem: "offline" } }), [
    { text: "The plugin list is the one built into spakky.", values: [] },
    { text: "It could not be downloaded: {0}", values: ["offline"] },
  ]);
  assert.deepStrictEqual(listSource({ ...CATALOG, list: undefined }), []);
});
