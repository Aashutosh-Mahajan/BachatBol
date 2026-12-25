// Ajv validators for every wire format. Used by the tests; web/ can import it too.
import Ajv from "ajv/dist/2020.js";
import addFormats from "ajv-formats";
import { readFileSync } from "node:fs";

const schema = JSON.parse(readFileSync(new URL("./generated/schema.json", import.meta.url), "utf8"));
const ajv = new Ajv({ allErrors: true, strict: true, strictTypes: false, strictRequired: false });
addFormats(ajv);
// JSON Schema cannot add numbers up, so this keyword does: lines must equal the named total.
ajv.addKeyword({
  keyword: "x-lines-sum-to",
  type: "object",
  schemaType: "string",
  validate: (total, data) =>
    data[total] == null || !Array.isArray(data.lines) ||
    data.lines.reduce((sum, line) => sum + line.amount_paise, 0) === data[total],
});
ajv.addSchema(schema, "contracts");

export const modelNames = Object.keys(schema.properties);
export const validator = (name) => ajv.getSchema(`contracts#/$defs/${name}`);
