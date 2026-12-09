import * as assert from "node:assert";
import { test } from "node:test";
import { dueStep, PENDING_STEP_MS } from "../nextStep";

const NOW = 1_000_000;
const STORED = { directory: "/work/shop", step: "run", at: NOW - 1000 };

test("a stored step is due once its project is a folder of the workspace", () => {
  assert.deepStrictEqual(dueStep(STORED, ["/work/other", "/work/shop"], NOW), STORED);
  assert.strictEqual(dueStep(STORED, ["/work/other"], NOW), undefined);
  assert.strictEqual(dueStep(STORED, [], NOW), undefined);
});

test("a step asked for too long ago is not done", () => {
  assert.strictEqual(dueStep({ ...STORED, at: NOW - PENDING_STEP_MS - 1 }, ["/work/shop"], NOW), undefined);
  assert.deepStrictEqual(dueStep({ ...STORED, at: NOW - PENDING_STEP_MS }, ["/work/shop"], NOW)?.step, "run");
});

test("what was stored by something else is not a step", () => {
  for (const stored of [undefined, null, "run", { ...STORED, step: "delete" }, { ...STORED, at: "now" }, { step: "run", at: NOW }]) {
    assert.strictEqual(dueStep(stored, ["/work/shop"], NOW), undefined, JSON.stringify(stored));
  }
});
