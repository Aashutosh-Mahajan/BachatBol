import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import drafted from "../lib/i18n/statement.json" with { type: "json" };

// Every text on the statement screen exists in all nine other languages, with no English left over.
const panel = readFileSync(new URL("../components/StatementPanel.tsx", import.meta.url), "utf8");
const used = [...new Set([...panel.matchAll(/say\(\s*"([^"]*)",/g)].map((m) => m[1]))].sort();
assert.ok(used.length >= 40);
const langs = ["bn-IN", "ta-IN", "te-IN", "kn-IN", "ml-IN", "mr-IN", "gu-IN", "pa-IN", "od-IN"];
assert.deepEqual(Object.keys(drafted).sort(), [...langs].sort());
for (const lang of langs) {
  assert.deepEqual(Object.keys(drafted[lang]).sort(), used, lang);
  for (const [en, text] of Object.entries(drafted[lang])) {
    assert.doesNotMatch(text.replace(/PDF|MB|Sarvam|BachatBol/g, ""), /[A-Za-z{}]/, `${lang} ${en}`);
    assert.equal(text.includes("10 MB"), en.includes("10 MB"), `${lang} ${en}`);
    assert.equal(text.includes("Sarvam"), en.includes("Sarvam"), `${lang} ${en}`);
  }
}
console.log("statement words ok");
