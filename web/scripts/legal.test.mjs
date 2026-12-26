import assert from "node:assert/strict";
import { DELETE_ACCOUNT, PRIVACY, SUPPORT_EMAIL } from "../lib/legal.ts";

for (const doc of [PRIVACY, DELETE_ACCOUNT]) {
  assert.equal(doc.en.sections.length, doc.hi.sections.length);
  doc.en.sections.forEach((s, i) => assert.equal(s.body.length, doc.hi.sections[i].body.length, s.title));
  for (const page of [doc.en, doc.hi]) assert.match(page.intro, /BachatBol.*Developer’s Coffee/);
}
if (process.env.RELEASE) assert.match(SUPPORT_EMAIL, /^[^@\s]+@[^@\s]+\.[^@\s]+$/, "Add the support email before release");
console.log("legal ok", SUPPORT_EMAIL ? "" : "(support email still missing)");
