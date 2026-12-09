import * as assert from "node:assert";
import { test } from "node:test";
import { isImageTag, nameProblem } from "../names";

test("a name the command may judge has no problem here", () => {
  for (const name of ["shop", "Order", "order_line", "my-shop", "  shop  ", "3d", "한글"]) {
    assert.strictEqual(nameProblem(name), undefined, name);
  }
});

test("an empty name, an option and a path are caught before the command runs", () => {
  assert.strictEqual(nameProblem(""), "empty");
  assert.strictEqual(nameProblem("   "), "empty");
  assert.strictEqual(nameProblem("--force"), "option");
  assert.strictEqual(nameProblem("-x"), "option");
  assert.strictEqual(nameProblem("my shop"), "separator");
  assert.strictEqual(nameProblem("../shop"), "separator");
  assert.strictEqual(nameProblem("a\\b"), "separator");
});

test("an image tag is empty or made of the characters a registry reference has", () => {
  for (const tag of ["", "shop", "shop:0.1.0", "ghcr.io/acme/shop:latest", "localhost:5000/shop", "shop@sha256:abc"]) {
    assert.ok(isImageTag(tag), tag);
  }
  for (const tag of ["-t", "shop latest", "shop;rm", "$(id)", ":tag"]) {
    assert.ok(!isImageTag(tag), tag);
  }
});
