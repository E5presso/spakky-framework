import * as assert from "node:assert";
import * as fs from "node:fs";
import * as path from "node:path";
import { afterEach, test } from "node:test";
import korean from "../l10n/ko.json";
import { POD_KINDS } from "../podGroups";
import { chooseLanguage, setLanguage, t } from "../text";

const SOURCE = path.resolve(__dirname, "..", "..", "src");
const PAGE = path.resolve(__dirname, "..", "..", "media", "flow.js");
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
  "Open Settings",
  "Show Output",
  "Event Flow",
  "resolved",
  "collection",
  "qualified",
  "ambiguous",
  "missing",
  "external",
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

test("every text the extension and the panel translate is in the Korean bundle", () => {
  const files = fs
    .readdirSync(SOURCE)
    .filter((name) => name.endsWith(".ts"))
    .map((name) => path.join(SOURCE, name));
  const texts = new Set([...files, PAGE].flatMap(textsOf).concat(INDIRECT));
  const bundle: Record<string, string> = korean;

  const missing = [...texts].filter((text) => !(text in bundle));
  const unused = Object.keys(bundle).filter((text) => !texts.has(text));

  assert.deepStrictEqual(missing, []);
  assert.deepStrictEqual(unused, []);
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

  assert.strictEqual(bodies.length, 5);
  for (const body of bodies) {
    assert.deepStrictEqual(shape(`${body}.nls.ko.md`), shape(`${body}.md`), body);
    assert.strictEqual(blocks(`${body}.nls.ko.md`), blocks(`${body}.md`), body);
  }
});
