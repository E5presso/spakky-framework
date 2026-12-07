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
 * Returns the English text in the chosen language, with `{0}`, `{1}` replaced by the values.
 *
 * A placeholder without a value stays as written, for a caller that fills it in later.
 */
export function t(text: string, ...values: (string | number)[]): string {
  return (BUNDLES[current][text] ?? text).replace(/\{(\d+)\}/g, (placeholder, index) =>
    Number(index) < values.length ? String(values[Number(index)]) : placeholder,
  );
}
