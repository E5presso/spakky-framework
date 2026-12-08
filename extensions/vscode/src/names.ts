/**
 * What the editor checks about a typed name before it asks the `spakky` command.
 *
 * The command decides whether a name is valid (`spakky init --dry-run`, `spakky generate
 * --dry-run`) and its message is shown as it is. These checks only catch what must never
 * reach a command line as a name, and what needs no command to see.
 */
export type NameProblem = "empty" | "option" | "separator";

const SEPARATORS = /[\s/\\]/;

/** The problem of a project, class or package name, or undefined when the command may judge it. */
export function nameProblem(name: string): NameProblem | undefined {
  const trimmed = name.trim();
  if (!trimmed) {
    return "empty";
  }
  if (trimmed.startsWith("-")) {
    // The command would read it as one of its options.
    return "option";
  }
  if (SEPARATORS.test(trimmed)) {
    return "separator";
  }
  return undefined;
}

/** English sentence for a problem; callers hand it to `t`. */
export const NAME_PROBLEMS: Record<NameProblem, string> = {
  empty: "Enter a name.",
  option: "A name cannot start with '-'.",
  separator: "A name cannot contain spaces or path separators.",
};

const TAG_CHARACTERS = /^[\w][\w.\-/:@]*$/;

/** Whether an image tag can be passed on to the container engine; empty means the default tag. */
export function isImageTag(tag: string): boolean {
  return tag === "" || TAG_CHARACTERS.test(tag);
}
