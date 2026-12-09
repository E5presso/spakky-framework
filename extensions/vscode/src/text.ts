import korean from "./l10n/ko.json";

/** Languages the extension's own words are written in. */
export type Language = "en" | "ko";

const BUNDLES: Record<Language, Record<string, string>> = { en: {}, ko: korean };
const KOREAN_LOCALE = "ko";
let current: Language = "en";

/**
 * Picks the language from the editor's display language: Korean for `ko` and `ko-KR`,
 * English for any other. `override` (the environment variable SPAKKY_LANGUAGE, which the
 * extension's own tests set) names the display language instead when it is not empty.
 */
export function chooseLanguage(displayLanguage: string, override?: string): Language {
  return (override || displayLanguage).toLowerCase().split(/[-_]/)[0] === KOREAN_LOCALE ? "ko" : "en";
}

export function setLanguage(language: Language): void {
  current = language;
}

export function language(): Language {
  return current;
}

/**
 * A text the `spakky` command line prints with `--json`: English, and the other languages
 * its author wrote. The command line has no language setting, so the editor picks.
 */
export type LocalizedText = { en: string } & Partial<Record<Language, string>>;

/** Returns the text in the chosen language, or in English when it is not written in that one. */
export function localized(text: LocalizedText | string): string {
  // A command line older than the localized catalog prints the English text alone.
  if (typeof text === "string") {
    return text;
  }
  return text[current] || text.en;
}

/**
 * Escapes text for a Markdown tooltip, so that a description written by the author of a
 * third-party plugin shows as written: no links, images, emphasis or `$(icon)`.
 */
export function plainMarkdown(text: string): string {
  return text.replace(/[\\`*_{}[\]()#+\-.!|<>~$]/g, (character) => `\\${character}`);
}

/**
 * Returns the English text in the chosen language, with `{0}`, `{1}` replaced by the values.
 *
 * A placeholder without a value stays as written, for a caller that fills it in later.
 */
export function t(text: string, ...values: (string | number)[]): string {
  return (BUNDLES[current][text] ?? text).replace(/\{(\d+)\}/g, (placeholder, index) =>
    Number(index) < values.length ? String(values[Number(index)]) : placeholder,
  );
}
