// Run from contracts/: npm test
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { test } from "node:test";
import { modelNames, validator } from "../validate.mjs";

for (const kind of ["valid", "invalid"]) {
  const dir = new URL(`../examples/${kind}/`, import.meta.url);
  const files = readdirSync(dir).filter((f) => f.endsWith(".json"));
  for (const file of files) {
    test(`${kind}: ${file}`, () => {
      const check = validator(file.split(".")[0]);
      const ok = check(JSON.parse(readFileSync(new URL(file, dir), "utf8")));
      assert.equal(ok, kind === "valid", JSON.stringify(check.errors));
    });
  }
  test(`every model has a ${kind} example`, () =>
    assert.deepEqual(new Set(files.map((f) => f.split(".")[0])), new Set(modelNames)));
}
