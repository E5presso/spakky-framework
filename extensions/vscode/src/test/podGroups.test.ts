import * as assert from "node:assert";
import { test } from "node:test";
import { Pod, PodDependency } from "../model";
import { groupPods, iconOf, kindOf, problemsOf, testPodCount } from "../podGroups";

function dependency(state: string): PodDependency {
  return { name: "ledger", type: "ILedger", state, place: { path: "billing/app.py", line: 3 }, pods: [] };
}

function pod(name: string, changes: Partial<Pod> = {}): Pod {
  return {
    id: `billing.app.${name}`,
    name,
    place: { path: "billing/app.py", line: 1 },
    stereotype: "Pod",
    service: "apps/billing",
    primary: false,
    test: false,
    dependencies: [],
    injectedInto: [],
    ...changes,
  };
}

test("stereotype written in either spelling is the same kind", () => {
  assert.strictEqual(kindOf(pod("A", { stereotype: "UseCase" })).label, "Use Cases");
  assert.strictEqual(kindOf(pod("A", { stereotype: "use_case" })).label, "Use Cases");
  assert.strictEqual(kindOf(pod("A", { stereotype: "ApiController" })).label, "Controllers");
  assert.strictEqual(kindOf(pod("A", { stereotype: "Scheduled" })).label, "Pods");
});

test("icon follows the stereotype where it differs from its kind", () => {
  assert.strictEqual(iconOf(pod("A", { stereotype: "api_controller" })), "globe");
  assert.strictEqual(iconOf(pod("A", { stereotype: "Controller" })), "plug");
  assert.strictEqual(iconOf(pod("A")), "symbol-class");
});

test("problems count ambiguous and missing parameters outside tests", () => {
  const dependencies = [dependency("ambiguous"), dependency("missing"), dependency("resolved"), dependency("external")];
  assert.strictEqual(problemsOf(pod("A", { dependencies })), 2);
  assert.strictEqual(problemsOf(pod("A", { dependencies, test: true })), 0);
});

test("pods are grouped by service, then kind in a fixed order, then name", () => {
  const groups = groupPods(
    [
      pod("Zebra", { stereotype: "Repository" }),
      pod("Beta", { stereotype: "use_case" }),
      pod("Alpha", { stereotype: "UseCase", dependencies: [dependency("missing")] }),
      pod("Ledger", { service: "apps/audit" }),
      pod("Clock", { service: "(shared)" }),
      pod("FakeLedger", { test: true }),
    ],
    false,
  );

  assert.deepStrictEqual(
    groups.map((group) => [group.service, group.name, group.parent, group.pods, group.problems]),
    [
      ["(shared)", "(shared)", "", 1, 0],
      ["apps/audit", "audit", "apps", 1, 0],
      ["apps/billing", "billing", "apps", 3, 1],
    ],
  );
  assert.deepStrictEqual(
    groups[2].kinds.map((group) => [group.kind.label, group.pods.map((member) => member.name)]),
    [
      ["Use Cases", ["Alpha", "Beta"]],
      ["Repositories", ["Zebra"]],
    ],
  );
});

test("pods of tests are listed only when asked for", () => {
  const pods = [pod("Ledger"), pod("FakeLedger", { test: true, service: "apps/billing" })];

  assert.strictEqual(testPodCount(pods), 1);
  assert.deepStrictEqual(
    groupPods(pods, true)[0].kinds[0].pods.map((member) => member.name),
    ["FakeLedger", "Ledger"],
  );
  assert.strictEqual(groupPods(pods, false)[0].pods, 1);
});
