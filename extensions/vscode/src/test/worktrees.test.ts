import * as assert from "node:assert";
import * as path from "node:path";
import { test } from "node:test";
import { excludeGlob, isInside, worktreeIn, worktreeRootOf } from "../worktrees";

const REPOSITORY = path.resolve("/work/shop");
const WORKTREE = path.join(REPOSITORY, ".claude", "worktrees", "agent-1");

test("the gitdir file of a linked worktree names the .git file in the worktree's folder", () => {
  assert.strictEqual(worktreeRootOf(`${path.join(WORKTREE, ".git")}\n`), WORKTREE);
});

test("a gitdir file that is empty or holds a relative path names no worktree", () => {
  assert.strictEqual(worktreeRootOf("\n"), undefined);
  assert.strictEqual(worktreeRootOf("../agent-1/.git\n"), undefined);
});

test("a manifest in a worktree is inside it, one in a folder that only starts with the same name is not", () => {
  assert.ok(isInside(path.join(WORKTREE, "apps", "orders", "pyproject.toml"), [WORKTREE]));
  assert.ok(!isInside(path.join(`${WORKTREE}0`, "pyproject.toml"), [WORKTREE]));
  assert.ok(!isInside(path.join(REPOSITORY, "apps", "orders", "pyproject.toml"), [WORKTREE]));
});

test("a worktree in a workspace folder is excluded by its path from that folder", () => {
  assert.strictEqual(
    excludeGlob(["**/.venv/**", "**/dist/**"], [REPOSITORY], [WORKTREE]),
    "{**/.venv/**,**/dist/**,.claude/worktrees/agent-1/**}",
  );
});

test("a worktree outside the workspace folders adds nothing to the exclude glob", () => {
  assert.strictEqual(excludeGlob(["**/.venv/**"], [REPOSITORY], [path.resolve("/work/shop-review")]), "{**/.venv/**}");
});

test("the characters of a worktree's path that mean something in a glob match only themselves", () => {
  assert.strictEqual(
    excludeGlob([], [REPOSITORY], [path.join(REPOSITORY, "trees", "fix{a,b}*")]),
    "{trees/fix[{]a[,]b[}][*]/**}",
  );
});

test("a worktree git names by its real path is named by the folder as the editor opened it", () => {
  const opened = path.resolve("/var/work/shop");
  const real = path.resolve("/private/var/work/shop");
  assert.strictEqual(
    worktreeIn(opened, real, path.join(real, ".claude", "worktrees", "agent-1")),
    path.join(opened, ".claude", "worktrees", "agent-1"),
  );
});

test("a worktree beside the workspace folder, and the folder itself, are no worktree in it", () => {
  assert.strictEqual(worktreeIn(REPOSITORY, REPOSITORY, path.resolve("/work/shop-review")), undefined);
  assert.strictEqual(worktreeIn(REPOSITORY, REPOSITORY, REPOSITORY), undefined);
});
