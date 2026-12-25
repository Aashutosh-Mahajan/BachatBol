// Prints TypeScript types for the schema file given as the first argument.
import { compile } from "json-schema-to-typescript";
import { readFileSync } from "node:fs";

const schema = JSON.parse(readFileSync(process.argv[2], "utf8"));

// Rules (if/then/else, allOf, x-*) and field titles add noise to types, not meaning.
const clean = (node, inProps = false) => {
  if (Array.isArray(node)) return node.map((n) => clean(n));
  if (!node || typeof node !== "object") return node;
  const out = {};
  for (const [k, v] of Object.entries(node)) {
    if (!inProps && (["if", "then", "else", "allOf", "title"].includes(k) || k.startsWith("x-"))) continue;
    if (!inProps && (k === "minItems" || k === "maxItems")) continue;
    out[k] = clean(v, !inProps && (k === "properties" || k === "$defs"));
  }
  return out;
};

process.stdout.write(
  await compile({ ...clean(schema), title: "Contracts" }, "Contracts", {
    bannerComment: "/* Generated from contracts/models.py. Do not edit. Run: python -m contracts.export */",
    additionalProperties: false,
    unreachableDefinitions: true,
  }),
);
