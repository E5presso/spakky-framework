import * as assert from "node:assert";
import * as fs from "node:fs";
import * as path from "node:path";
import { afterEach, test } from "node:test";
import korean from "../l10n/ko.json";
import { CheckDiagnostic } from "../cliModel";
import { FINDING_WORDS, findingWords } from "../findings";
import { setLanguage } from "../text";

/** The file of the command line that names the rules of `spakky check`. */
const RULES_SOURCE = path.resolve(__dirname, "..", "..", "..", "spakky-cli", "src", "places.rs");

function diagnostic(extra: Partial<CheckDiagnostic>): CheckDiagnostic {
  return { path: "src/shop/a.py", line: 3, column: 1, severity: "warning", source: "pods", message: "As the command says it.", related: [], ...extra };
}

/** The rule codes the command line can print: the constants its `RULES` array lists. */
function rulesOfTheCommand(): string[] {
  const source = fs.readFileSync(RULES_SOURCE, "utf8");
  const listed = /pub const RULES: \[&str; \d+\] = \[([\s\S]*?)\];/.exec(source)?.[1] ?? "";
  const names = [...listed.matchAll(/[A-Z_]+/g)].map((match) => match[0]);
  return names.map((name) => new RegExp(`pub const ${name}: &str = "([a-z-]+)";`).exec(source)?.[1] ?? `${name} has no value`);
}

afterEach(() => setLanguage("en"));

test("every rule of spakky check has words here, in Korean too, and no rule here is unknown to the command", () => {
  const rules = rulesOfTheCommand();
  const bundle: Record<string, string> = korean;

  assert.ok(rules.length > 0);
  assert.deepStrictEqual(Object.keys(FINDING_WORDS).sort(), [...rules].sort());
  for (const [code, words] of Object.entries(FINDING_WORDS)) {
    assert.ok(words.title in bundle, `${code}: no Korean title`);
    assert.ok(words.sentence in bundle, `${code}: no Korean sentence`);
  }
});

test("a finding is worded from its code and arguments in the display language", () => {
  const missing = diagnostic({ code: "missing-pod", arguments: { type: "IClock" } });
  const ambiguous = diagnostic({ code: "ambiguous-injection", arguments: { type: "INotifier", candidates: ["Email", "Sms"] } });
  const cycle = diagnostic({ code: "event-cycle", arguments: { chain: ["A", "B", "A"], emitted: "B", back_to: "A" } });

  assert.deepStrictEqual(findingWords(missing), { title: "No pod: IClock", sentence: "No pod in this workspace provides IClock." });
  assert.strictEqual(
    findingWords(ambiguous).sentence,
    "2 pods provide INotifier (Email, Sms). Mark one with @Primary, or select one with a Qualifier.",
  );
  assert.strictEqual(findingWords(cycle).title, "Event cycle: A -> B -> A");
  setLanguage("ko");
  assert.deepStrictEqual(findingWords(missing), {
    title: "Pod 없음: IClock",
    sentence: "이 워크스페이스에 IClock 타입을 제공하는 Pod가 없습니다.",
  });
  assert.strictEqual(
    findingWords(ambiguous).sentence,
    "INotifier 타입을 제공하는 Pod가 2개입니다(Email, Sms). 하나에 @Primary를 붙이거나 Qualifier로 고르세요.",
  );
});

test("a finding without a known code, or without its arguments, keeps the words of the command", () => {
  const plain = { title: "As the command says it.", sentence: "As the command says it." };

  assert.deepStrictEqual(findingWords(diagnostic({})), plain);
  assert.deepStrictEqual(findingWords(diagnostic({ code: "new-rule", arguments: { type: "IClock" } })), plain);
  assert.deepStrictEqual(findingWords(diagnostic({ code: "missing-pod", arguments: {} })), plain);
  assert.deepStrictEqual(findingWords(diagnostic({ code: "missing-pod" })), plain);
});
