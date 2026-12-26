import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { turnOnApp } from "../lib/captureOn.ts";

async function run({ allowed = true, same = [true, true], fail = false } = {}) {
  const log = [];
  const accounts = [...same];
  const result = await turnOnApp({
    phoneAllowed: async () => allowed,
    askPhone: () => log.push("ask"),
    sameAccount: () => accounts.shift(),
    tellServer: async () => {
      log.push("server");
      if (fail) throw new Error("offline");
    },
    enable: () => log.push("enable"),
  }).catch((err) => err.message);
  return [result, ...log];
}

assert.deepEqual(await run(), ["on", "server", "enable"], "the server knows before the app is read");
assert.deepEqual(await run({ allowed: false }), ["ask_phone", "ask"], "no permission on the phone: only ask");
assert.deepEqual(await run({ fail: true }), ["offline", "server"], "the app stays off when the server was not told");
assert.deepEqual(await run({ same: [false] }), ["changed"], "another account: nothing is sent");
assert.deepEqual(await run({ same: [true, false] }), ["changed", "server"], "account changed on the way: stays off");

const page = readFileSync(new URL("../app/settings/page.tsx", import.meta.url), "utf8");
assert.equal(page.match(/nativeSetAppEnabled\(packageName, true\)/g)?.length, 1, "one way to turn an app on");
assert.match(page, /tellServer: \(\) => postConsent\("notification_capture", accountId, true\)/);

console.log("capture-on: ok");
