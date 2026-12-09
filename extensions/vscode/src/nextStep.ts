/** What the page of a created project offers to do with it next. */
export type NextStep = "run" | "generate" | "plugins";

export const NEXT_STEPS: readonly string[] = ["run", "generate", "plugins"];

/** A step that waits for its project to be in the workspace: opening a folder restarts the extension. */
export interface PendingStep {
  directory: string;
  step: NextStep;
  /** When it was asked for, in milliseconds since the epoch. */
  at: number;
}

/** A step asked for longer ago than this is forgotten: the window it was meant for never opened. */
export const PENDING_STEP_MS = 5 * 60 * 1000;

/**
 * The step to do now: one that was stored, is not too old, and whose project is one of `folders`.
 * Anything else that was stored reads as nothing.
 */
export function dueStep(stored: unknown, folders: readonly string[], now: number): PendingStep | undefined {
  if (typeof stored !== "object" || stored === null) {
    return undefined;
  }
  const { directory, step, at } = stored as Record<string, unknown>;
  if (typeof directory !== "string" || typeof step !== "string" || typeof at !== "number" || !NEXT_STEPS.includes(step)) {
    return undefined;
  }
  if (now - at > PENDING_STEP_MS || now < at || !folders.includes(directory)) {
    return undefined;
  }
  return { directory, step: step as NextStep, at };
}
