import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fill, t } from "../lib/copy.ts";

const page = readFileSync(new URL("../app/page.tsx", import.meta.url), "utf8");
const signIn = readFileSync(new URL("../components/SignIn.tsx", import.meta.url), "utf8");
const recovery = readFileSync(new URL("../components/RecoveryStartForm.tsx", import.meta.url), "utf8");
const shell = readFileSync(new URL("../components/Shell.tsx", import.meta.url), "utf8");
const css = readFileSync(new URL("../app/globals.css", import.meta.url), "utf8");

// Sign-in and recovery share one open panel, so only the chosen form is on screen.
assert.match(page, /startPanel/);
assert.match(page, /panel=\{startPanel\}/);
assert.match(signIn, /panel !== "login"/);
assert.match(signIn, /panel === "recovery"/);
assert.match(recovery, /panel !== "recovery"/);
assert.match(recovery, /panel === "login"/);

// Desktop start keeps the hero and the legal links in the left column.
assert.match(page, /className="start-main"/);
assert.match(css, /\.start-main/);

// The language name sits in the middle of its pill, and the native select text stays hidden.
assert.match(css, /\.lang-pick select[\s\S]*appearance:\s*none/);
assert.match(css, /\.lang-pick select[\s\S]*opacity:\s*0/);
assert.match(css, /select \{[\s\S]*line-height:\s*1\.35/);

// Bills keeps its menu place before the ledger answers.
assert.match(shell, /useState\(true\)/);
assert.match(shell, /showBills/);

const DATE_AFTER_WHEN = {
  "ta-IN": /\{when\}\s*அன்று/,
  "ml-IN": /\{when\}\s*സമയത്ത്/,
  "mr-IN": /\{when\}\s*ला/,
  "gu-IN": /\{when\}\s*માં/,
  "pa-IN": /\{when\}\s*ਨੂੰ/,
  "od-IN": /\{when\}\s*ରେ/,
};

for (const lang of ["bn-IN", "gu-IN", "kn-IN", "ml-IN", "mr-IN", "od-IN", "pa-IN", "ta-IN", "te-IN"]) {
  for (const key of ["headRunsOut", "headLowest", "headNotEnough"]) {
    const template = t(lang, key);
    const particle = DATE_AFTER_WHEN[lang];
    if (particle) assert.doesNotMatch(template, particle, `${lang} ${key} still treats today as a date`);
    const sentence = fill(lang, key, {
      when: t(lang, "buyToday"),
      item: t(lang, "item_headphones"),
      date: "5 January",
      amount: "₹1,900",
    });
    assert.equal(sentence.includes(`${t(lang, "buyToday")} அன்று`), false, `${lang} ${key}: ${sentence}`);
  }
}

assert.equal(
  fill("ta-IN", "headLowest", {
    when: t("ta-IN", "buyToday"),
    item: t("ta-IN", "item_headphones"),
    amount: "₹1,900",
    date: "5 January",
  }).startsWith("இன்று "),
  true,
);

console.log("final-fixes test passed");
