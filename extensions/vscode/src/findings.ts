import { CheckDiagnostic } from "./cliModel";
import { t } from "./text";

type Arguments = NonNullable<CheckDiagnostic["arguments"]>;

interface Wording {
  /** A few words for a row: the rule and what it is about. */
  title: string;
  /** The whole sentence, for a tooltip. */
  sentence: string;
  /** The values of `{0}`, `{1}`, … in both, from the arguments of the finding. */
  values: (given: Arguments) => unknown[];
}

const CHAIN_ARROW = " -> ";

function names(value: unknown): unknown {
  return Array.isArray(value) ? value.join(", ") : undefined;
}

function chain(value: unknown): unknown {
  return Array.isArray(value) ? value.join(CHAIN_ARROW) : undefined;
}

/**
 * How each rule of `spakky check` reads, by the `code` of its findings. The English words are
 * the ones the command prints; `t` gives them in the editor's display language.
 */
export const FINDING_WORDS: Record<string, Wording> = {
  "ambiguous-injection": {
    title: "Ambiguous pod: {0}",
    sentence: "{1} pods provide {0} ({2}). Mark one with @Primary, or select one with a Qualifier.",
    values: (given) => [given.type, Array.isArray(given.candidates) ? given.candidates.length : undefined, names(given.candidates)],
  },
  "missing-pod": {
    title: "No pod: {0}",
    sentence: "No pod in this workspace provides {0}.",
    values: (given) => [given.type],
  },
  "pod-cycle": {
    title: "Pod cycle: {0}",
    sentence: "Pod dependency cycle: {0}.",
    values: (given) => [chain(given.chain)],
  },
  "event-cycle": {
    title: "Event cycle: {0}",
    sentence: "Event cycle: {0}. This call emits {1}, which leads back to {2}.",
    values: (given) => [chain(given.chain), given.emitted, given.back_to],
  },
  "unreadable-emission": {
    title: "Unreadable event type",
    sentence: "The event type of this publish call cannot be read from the code.",
    values: () => [],
  },
  "no-receiver": {
    title: "No handler: {0}",
    sentence: "No handler in this workspace receives {0}.",
    values: (given) => [given.event],
  },
  "no-fault-handler": {
    title: "No @on_fault: {0}",
    sentence: "No @on_fault handler undoes {0} when its receiver fails.",
    values: (given) => [given.event],
  },
};

/** English words of the findings; `t` receives them through `findingWords`. */
export const FINDING_TEXTS = Object.values(FINDING_WORDS).flatMap((words) => [words.title, words.sentence]);

/**
 * What a finding says, in the editor's display language: a short title and the whole sentence.
 * A finding of a rule this version does not know, or of a command that names no rule, is shown
 * with the command's own message.
 */
export function findingWords(diagnostic: CheckDiagnostic): { title: string; sentence: string } {
  const words = diagnostic.code ? FINDING_WORDS[diagnostic.code] : undefined;
  const values = words?.values(diagnostic.arguments ?? {});
  if (!words || !values || !values.every((value) => typeof value === "string" || typeof value === "number")) {
    return { title: diagnostic.message, sentence: diagnostic.message };
  }
  const filled = values as (string | number)[];
  return { title: t(words.title, ...filled), sentence: t(words.sentence, ...filled) };
}
