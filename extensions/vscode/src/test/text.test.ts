import * as assert from "node:assert";
import * as fs from "node:fs";
import * as path from "node:path";
import { afterEach, test } from "node:test";
import korean from "../l10n/ko.json";
import { FINDING_TEXTS } from "../findings";
import { CATEGORY_TITLES } from "../generateKinds";
import { NAME_PROBLEMS } from "../names";
import { LIST_SOURCE_TEXTS } from "../pluginGroups";
import { POD_KINDS } from "../podGroups";
import { ROUTE_KINDS } from "../routeGroups";
import { chooseLanguage, localized, plainMarkdown, setLanguage, t } from "../text";

const SOURCE = path.resolve(__dirname, "..", "..", "src");
const MEDIA = path.resolve(__dirname, "..", "..", "media");
const PAGES = ["flow.js", "newProject.js"].map((name) => path.join(MEDIA, name));
/** A call `t("...")` or `t('...')` with its text written in place. */
const TRANSLATED = /\bt\(\s*(?:"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)')/g;
/** Texts handed to `t` through a constant or a table instead of in place. */
const INDIRECT = [
  ...POD_KINDS.map((kind) => kind.label),
  "one pod is injected",
  "every pod of the type is injected as a collection",
  "its Qualifier chooses a pod when the application starts",
  "several pods fit and none is chosen",
  "no pod in this workspace provides the type",
  "provided outside this workspace",
  "Enable for Python",
  "Don't Show Again",
  "Copy Install Command",
  "Copy Update Command",
  "Open Settings",
  "Show Output",
  "Event Flow",
  "resolved",
  "collection",
  "qualified",
  "ambiguous",
  "missing",
  "external",
  ...LIST_SOURCE_TEXTS,
  ...Object.values(CATEGORY_TITLES),
  ...Object.values(NAME_PROBLEMS),
  ...ROUTE_KINDS.map((kind) => kind.label),
  ...FINDING_TEXTS,
  "Other",
  "The editor runs spakky {0}, and the project pins spakky-cli {1}.",
  "Spakky packages are on different versions: spakky {0}, but {1}.",
  "Stopped",
  "Starting",
  "Running",
  "Failed",
  "Installed",
  "Available",
  "{0} error",
  "{0} errors",
  "{0} warning",
  "{0} warnings",
  "No problems in {0} file",
  "No problems in {0} files",
  "{0} entry point",
  "{0} entry points",
  "Add Plugin",
  "New Project",
  "Remove",
  "Find Imports",
  "Open Problems",
  "Check Again",
  "Install Python Debugger",
  "Select Folder",
  "New Spakky Project",
];

function textsOf(file: string): string[] {
  const source = fs.readFileSync(file, "utf8");
  return [...source.matchAll(TRANSLATED)].map((match) => (match[1] ?? match[2]).replace(/\\(.)/g, "$1"));
}

afterEach(() => setLanguage("en"));

test("language follows the display language unless the override names another", () => {
  assert.strictEqual(chooseLanguage("ko"), "ko");
  assert.strictEqual(chooseLanguage("ko-KR"), "ko");
  assert.strictEqual(chooseLanguage("en-US"), "en");
  assert.strictEqual(chooseLanguage("kok"), "en");
  assert.strictEqual(chooseLanguage("en", "ko"), "ko");
  assert.strictEqual(chooseLanguage("ko", "en"), "en");
  assert.strictEqual(chooseLanguage("ko", ""), "ko");
});

test("text is English until Korean is chosen, with its values filled in", () => {
  assert.strictEqual(t("{0} pods", 3), "3 pods");
  setLanguage("ko");
  assert.strictEqual(t("{0} pods", 3), "Pod 3개");
  assert.strictEqual(t("Dependencies: {0} · Injected into: {1}", 2, 5), "받는 Pod 2개 · 주입되는 곳 5곳");
  assert.strictEqual(t("not in the bundle"), "not in the bundle");
  assert.strictEqual(t("{0} step before"), "{0}단계 앞");
});

test("a text of the command line is shown in the chosen language, or in English when it lacks that one", () => {
  const both = { en: "Served by uvicorn", ko: "uvicorn으로 실행" };
  const english = { en: "Acme storage" };

  assert.strictEqual(localized(both), "Served by uvicorn");
  setLanguage("ko");
  assert.strictEqual(localized(both), "uvicorn으로 실행");
  assert.strictEqual(localized(english), "Acme storage");
});

test("an empty translation falls back to English, and a plain string from an older command line is shown as is", () => {
  setLanguage("ko");

  assert.strictEqual(localized({ en: "Acme storage", ko: "" }), "Acme storage");
  assert.strictEqual(localized("Acme storage"), "Acme storage");
});

test("a third-party description shows in a Markdown tooltip as written, without links, images or icons", () => {
  const description = "Fast ![x](https://example.com/a.png) [docs](https://example.com) $(alert) *bold* <b>";

  const escaped = plainMarkdown(description);

  assert.ok(!/(^|[^\\])[[\]()*$<]/.test(escaped), escaped);
  assert.strictEqual(escaped.replace(/\\(.)/g, "$1"), description);
});

test("every text the extension and the panel translate is in the Korean bundle", () => {
  const files = fs
    .readdirSync(SOURCE)
    .filter((name) => name.endsWith(".ts"))
    .map((name) => path.join(SOURCE, name));
  const texts = new Set([...files, ...PAGES].flatMap(textsOf).concat(INDIRECT));
  const bundle: Record<string, string> = korean;

  const missing = [...texts].filter((text) => !(text in bundle));
  const unused = Object.keys(bundle).filter((text) => !texts.has(text));

  assert.deepStrictEqual(missing, []);
  assert.deepStrictEqual(unused, []);
});

test("each page is handed every word its script shows", () => {
  // A page cannot read the bundle: its panel lists the words, and a word left out stays English.
  const panels = { "flow.js": "flowPanel.ts", "newProject.js": "newProjectPanel.ts" };
  for (const [page, panel] of Object.entries(panels)) {
    const source = fs.readFileSync(path.join(SOURCE, panel), "utf8");
    const list = /const PAGE_WORDS = \[([\s\S]*?)\n\];/.exec(source)?.[1] ?? "";
    const handed = new Set([...list.matchAll(/"((?:[^"\\]|\\.)*)"/g)].map((match) => match[1].replace(/\\(.)/g, "$1")));
    const shown = new Set(textsOf(path.join(MEDIA, page)));

    assert.deepStrictEqual([...shown].filter((text) => !handed.has(text)), [], page);
    assert.deepStrictEqual([...handed].filter((text) => !shown.has(text)), [], page);
  }
});

test("the Korean manifest translates exactly the keys of the English one", () => {
  const read = (name: string): Record<string, string> =>
    JSON.parse(fs.readFileSync(path.resolve(SOURCE, "..", name), "utf8"));
  const manifest = fs.readFileSync(path.resolve(SOURCE, "..", "package.json"), "utf8");
  const used = [...manifest.matchAll(/"%([^%"]+)%"/g)].map((match) => match[1]).sort();

  assert.deepStrictEqual(Object.keys(read("package.nls.ko.json")).sort(), Object.keys(read("package.nls.json")).sort());
  assert.deepStrictEqual([...new Set(used)], Object.keys(read("package.nls.json")).sort());
});

test("every walkthrough step has a Korean body with the same structure", () => {
  const root = path.resolve(SOURCE, "..");
  const manifest = fs.readFileSync(path.join(root, "package.json"), "utf8");
  const bodies = [...manifest.matchAll(/"markdown": "([^"]+)\.md"/g)].map((match) => match[1]);
  // VS Code reads `<name>.nls.<display language>.md` in place of `<name>.md` when that file exists.
  const shape = (file: string): string[] =>
    fs
      .readFileSync(path.join(root, file), "utf8")
      .split("\n")
      .map((line) => /^(## |```\w*|- |\d+\. |\| )/.exec(line)?.[1] ?? "")
      .filter(Boolean);

  const blocks = (file: string): number =>
    fs.readFileSync(path.join(root, file), "utf8").trim().split(/\n{2,}/).length;

  assert.strictEqual(bodies.length, 9);
  for (const body of bodies) {
    assert.deepStrictEqual(shape(`${body}.nls.ko.md`), shape(`${body}.md`), body);
    assert.strictEqual(blocks(`${body}.nls.ko.md`), blocks(`${body}.md`), body);
  }
});
