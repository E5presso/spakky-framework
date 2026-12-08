import * as assert from "node:assert";
import { test } from "node:test";
import { fileToOpen, groupKinds, missingPlugins, pathArgument, pluginToAdd } from "../generateKinds";
import { CATALOG, installed, project } from "./fixtures";

test("kinds are listed by layer, an unknown layer last", () => {
  const groups = groupKinds(CATALOG.generate);

  assert.deepStrictEqual(
    groups.map((group) => [group.category, group.kinds.map((kind) => kind.name)]),
    [
      ["domain", ["entity"]],
      ["application", ["usecase"]],
      ["interfaces", ["controller"]],
      ["infrastructure", ["configuration"]],
      ["plugin", ["plugin"]],
      ["orchestration", ["saga"]],
    ],
  );
});

test("a folder inside the package is where the class goes", () => {
  assert.strictEqual(pathArgument("entity", "src/shop/orders", "shop"), "src/shop/orders");
  assert.strictEqual(pathArgument("entity", "src\\shop\\orders\\domain", "shop"), "src/shop/orders/domain");
});

test("the package folder, another package or a folder outside the source use the kind's own folder", () => {
  for (const folder of ["", "src", "src/shop", "src/other/orders", "tests", "docs/src/shop/x"]) {
    assert.strictEqual(pathArgument("entity", folder, "shop"), undefined, folder);
  }
  assert.strictEqual(pathArgument("entity", "src/shop/orders", null), undefined);
  assert.strictEqual(pathArgument("entity", undefined, "shop"), undefined);
  assert.strictEqual(pathArgument("entity", "src/shop/../../etc", "shop"), undefined);
});

test("a plugin package goes into any folder of the project but its root", () => {
  assert.strictEqual(pathArgument("plugin", "plugins", "shop"), "plugins");
  assert.strictEqual(pathArgument("plugin", "", "shop"), undefined);
  assert.strictEqual(pathArgument("plugin", "../elsewhere", "shop"), undefined);
});

test("framework packages a kind imports and the project lacks are named as spakky add takes them", () => {
  const [, entity, controller, configuration] = CATALOG.generate;
  const shop = project([installed("spakky-domain", "core", "16.0.0")]);

  assert.deepStrictEqual(missingPlugins(entity, shop), []);
  assert.deepStrictEqual(missingPlugins(controller, shop), ["fastapi"]);
  // Not a framework package: the command decides what to say about it.
  assert.deepStrictEqual(missingPlugins(configuration, shop), []);
});

test("the plugin a failed generate says to add is read from its message", () => {
  assert.strictEqual(pluginToAdd("controller needs spakky-fastapi; run `spakky add fastapi` first"), "fastapi");
  assert.strictEqual(pluginToAdd("`Order` already exists in src/shop/domain/order.py"), undefined);
});

test("of the written files the class is opened, not its package file or its test", () => {
  assert.strictEqual(
    fileToOpen(["src/shop/domain/__init__.py", "tests/domain/test_order.py", "src/shop/domain/order.py"]),
    "src/shop/domain/order.py",
  );
  assert.strictEqual(fileToOpen(["tests/test_order.py"]), "tests/test_order.py");
  assert.strictEqual(fileToOpen(["plugins/audit/pyproject.toml"]), "plugins/audit/pyproject.toml");
  assert.strictEqual(fileToOpen([]), undefined);
});
