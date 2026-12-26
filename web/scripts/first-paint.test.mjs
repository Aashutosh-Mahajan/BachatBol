import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");

// Delete waits until the page knows whether this is the demo.
assert.match(read("../app/settings/page.tsx"), /sessionKnown && !demo \?/);

// The exported pages must hold their text before any script runs: store reviewers and link previews read them that way.
for (const file of ["../components/Shell.tsx", "../components/Legal.tsx"]) {
  assert.doesNotMatch(read(file), /if \(!\w*[Rr]eady\)\s*\{?\s*return/, `${file} hides the page until a script runs`);
}
console.log("first-paint test passed");
