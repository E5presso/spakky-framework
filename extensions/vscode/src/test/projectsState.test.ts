import * as assert from "node:assert";
import { test } from "node:test";
import { CliError } from "../cli";
import { stateOf } from "../projectsState";

test("a spakky that rejects the commands of the views is older than the extension, not the absence of a project", () => {
  assert.strictEqual(stateOf(new CliError("usage", "unrecognized subcommand 'catalog'")), "outdated");
});

test("a spakky that is not found, or a project the command cannot read, keep their own states", () => {
  assert.strictEqual(stateOf(new CliError("missing", "spakky: not found")), "missing");
  assert.strictEqual(stateOf(new CliError("failure", "pyproject.toml does not parse")), "none");
  assert.strictEqual(stateOf(new Error("anything else")), "none");
});
