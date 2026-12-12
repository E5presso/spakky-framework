import * as path from "path";

/**
 * The folder of a linked worktree, from the text of its `gitdir` file.
 *
 * Git keeps one folder per linked worktree in `.git/worktrees/`; the `gitdir` file in it
 * holds the path of the `.git` file of that worktree.
 */
export function worktreeRootOf(gitdir: string): string | undefined {
  const file = gitdir.trim();
  // Git for Windows writes the path with forward slashes; `normalize` turns them.
  return file && path.isAbsolute(file) ? path.dirname(path.normalize(file)) : undefined;
}

/**
 * A worktree as a path below a workspace folder, or undefined when it lies elsewhere.
 *
 * Git writes the real path of a worktree, while the editor names a file by the folder as
 * it was opened, which can be a symbolic link (`/var` for `/private/var` on macOS) or
 * differ in the case of the drive letter. `realFolder` and `realWorktree` are the two with
 * the links resolved; the result is the worktree as the editor names it.
 */
export function worktreeIn(folder: string, realFolder: string, realWorktree: string): string | undefined {
  const relative = path.relative(realFolder, realWorktree);
  if (!relative || relative === ".." || relative.startsWith(`..${path.sep}`) || path.isAbsolute(relative)) {
    return undefined;
  }
  return path.join(folder, relative);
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
