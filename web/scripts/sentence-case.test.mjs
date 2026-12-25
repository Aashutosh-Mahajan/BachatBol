import assert from "node:assert/strict";
import { capitalizeSentences } from "../lib/sentenceCase.ts";

assert.equal(
  capitalizeSentences("Skip it for now. scooter at ₹90,000 does not fit your money this month."),
  "Skip it for now. Scooter at ₹90,000 does not fit your money this month.",
);
assert.equal(
  capitalizeSentences("Yes, buy it. headphones at ₹2,000 fits what is safe to spend today."),
  "Yes, buy it. Headphones at ₹2,000 fits what is safe to spend today.",
);
assert.equal(capitalizeSentences("scooter at ₹90,000 does not fit."), "Scooter at ₹90,000 does not fit.");
assert.equal(
  capitalizeSentences("अभी रहने दीजिए। scooter की कीमत ₹90,000 है।"),
  "अभी रहने दीजिए। Scooter की कीमत ₹90,000 है।",
);

console.log("sentence-case test passed");
