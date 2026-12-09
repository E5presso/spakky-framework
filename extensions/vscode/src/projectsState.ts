import { CliError } from "./cli";

/**
 * `outdated`: the `spakky` the editor runs (the project's own, when its environment has
 * one) does not know the commands the views use, as `spakky-cli` 0.3.0 does not.
 */
export type ProjectsState = "loading" | "missing" | "outdated" | "none" | "some";

/** The state of the views when reading the projects failed. */
export function stateOf(error: unknown): ProjectsState {
  if (!(error instanceof CliError)) {
    return "none";
  }
  // A `spakky` that rejects `catalog` or `info` as a usage error is older than the extension.
  return error.kind === "missing" ? "missing" : error.kind === "usage" ? "outdated" : "none";
}
