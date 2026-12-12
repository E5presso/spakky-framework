import * as path from "path";

/**
 * The folder of a linked worktree, from the text of its `gitdir` file.
 *
 * Git keeps one folder per linked worktree in `.git/worktrees/`; the `gitdir` file in it
 * holds the path of the `.git` file of that worktree.
 */
export function worktreeRootOf(gitdir: string): string | undefined {
  const file = gitdir.trim();
  return file && path.isAbsolute(file) ? path.dirname(file) : undefined;
}

/** Whether a file is in one of the folders. */
export function isInside(file: string, folders: readonly string[]): boolean {
  return folders.some((folder) => file === folder || file.startsWith(folder + path.sep));
}

/** A path as a glob that matches only that path: each character with a meaning in a glob is put in a class. */
function literal(text: string): string {
  return text.replace(/[*?[{},]/g, (character) => `[${character}]`);
}

/**
 * The exclude glob of the search for manifests: `skipped`, and every worktree that lies
 * in a workspace folder, as a path from that folder.
 */
export function excludeGlob(skipped: readonly string[], folders: readonly string[], worktrees: readonly string[]): string {
  const patterns = [...skipped];
  for (const worktree of worktrees) {
    for (const folder of folders) {
      if (worktree.startsWith(folder + path.sep)) {
        const relative = path.relative(folder, worktree).split(path.sep).map(literal).join("/");
        patterns.push(`${relative}/**`);
      }
    }
  }
  return `{${patterns.join(",")}}`;
}
