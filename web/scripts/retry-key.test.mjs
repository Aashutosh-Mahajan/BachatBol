import assert from "node:assert/strict";
import http from "node:http";
import { joinApiUrl } from "../lib/apiUrl.ts";
import { beginWrite, finishWrite } from "../lib/writeKey.ts";


assert.equal(joinApiUrl("/", "/captures/manual"), "/captures/manual");
assert.equal(joinApiUrl("", "/captures/manual"), "/captures/manual");
assert.equal(joinApiUrl("http://127.0.0.1:8000/", "/captures/manual"), "http://127.0.0.1:8000/captures/manual");
assert.notEqual(joinApiUrl("/", "/captures/manual"), "//captures/manual");

const payments = [];
const byKey = new Map();
let dropNextReply = true;

const server = http.createServer((req, res) => {
  if (req.method !== "POST" || req.url !== "/captures/manual") {
    res.writeHead(404);
    res.end();
    return;
  }
  const key = req.headers["idempotency-key"];
  const chunks = [];
  req.on("data", (chunk) => chunks.push(chunk));
  req.on("end", () => {
    const body = JSON.parse(Buffer.concat(chunks).toString("utf8"));
    let saved = key && byKey.get(key);
    if (!saved) {
      saved = { id: `pay-${payments.length + 1}`, amount_paise: body.amount_paise, merchant: body.merchant };
      payments.push(saved);
      if (key) byKey.set(key, saved);
    }
    if (dropNextReply) {
      dropNextReply = false;
      req.socket.destroy();
      return;
    }
    res.writeHead(200, { "Content-Type": "application/json" });
    res.end(JSON.stringify(saved));
  });
});

await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
const { port } = server.address();
const url = joinApiUrl(`http://127.0.0.1:${port}`, "/captures/manual");

async function save(form) {
  const key = beginWrite("captures/manual", form);
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json", "Idempotency-Key": key },
    body: JSON.stringify(form),
  });
  const data = await response.json();
  finishWrite("captures/manual");
  return data;
}

const form = { amount_paise: 9000, merchant: "Auto" };

await assert.rejects(() => save(form));
assert.equal(payments.length, 1, "server saved the payment even though the reply was lost");

const retry = await save(form);
assert.equal(payments.length, 1, "retry of the same write must not create a second payment");
assert.equal(retry.id, "pay-1");

const second = await save(form);
assert.equal(payments.length, 2, "a later deliberate identical payment must create a second row");
assert.equal(second.id, "pay-2");

server.close();
console.log("retry-key test passed: lost reply retry kept 1 payment; second save made 2");
