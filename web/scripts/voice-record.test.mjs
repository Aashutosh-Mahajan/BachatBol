import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { MAX_VOICE_MS, clampDurationMs, formatTimer, pickRecorderMime, voiceErrorKey } from "../lib/voice.ts";

assert.equal(pickRecorderMime((type) => type === "audio/webm;codecs=opus"), "audio/webm;codecs=opus");
assert.equal(pickRecorderMime((type) => type === "audio/mp4"), "audio/mp4");
assert.equal(pickRecorderMime(() => false), null);

assert.equal(clampDurationMs(0), 0);
assert.equal(clampDurationMs(12_400), 12_400);

// The server refuses clips over 30 s, so the mic must stop before that and say so.
assert.equal(MAX_VOICE_MS, 29_000);
assert.equal(clampDurationMs(29_000), 29_000);
assert.equal(clampDurationMs(45_000), 29_000);
assert.equal(formatTimer(MAX_VOICE_MS), "0:29");
const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const hints = read("../lib/copy.ts").match(/voiceHint: ".*"/g);
assert.equal(hints.length, 2);
for (const hint of hints) assert.match(hint, / 29 /);
const panel = read("../components/VoicePanel.tsx");
assert.match(read("../lib/useVoiceClip.ts"), /setTimeout\(\(\) => stop\(false\), maxMs\)/);
assert.match(read("../lib/useVoiceClip.ts"), /maxMs = MAX_VOICE_MS,/, "29 seconds unless a screen asks for less");
for (const user of ["../components/VoicePanel.tsx", "../components/SetupVoice.tsx"]) assert.doesNotMatch(read(user), /maxMs/);
assert.match(read("../components/VoiceControls.tsx"), /maxMs = MAX_VOICE_MS,[\s\S]*\{formatTimer\(maxMs\)\}/);

assert.equal(voiceErrorKey({ name: "NotAllowedError" }), "voiceBlocked");
assert.equal(voiceErrorKey({ name: "NotFoundError" }), "voiceNoMic");
assert.equal(voiceErrorKey({ status: 403, code: "CONSENT_REQUIRED" }), "voiceNeedConsent");
assert.equal(voiceErrorKey({ status: 429 }), "voiceTooMany");
assert.equal(voiceErrorKey({ status: 429, code: "RATE_LIMITED" }), "voiceTooMany");
assert.equal(voiceErrorKey({ status: 429, code: "SPEND_CAP_REACHED" }), "voiceDayLimit");
for (const key of ["voiceNoAmount", "voiceDayLimit"]) {
  assert.equal(read("../lib/copy.ts").match(new RegExp(`  ${key}: "`, "g"))?.length, 2, `${key} needs English and Hindi`);
}
assert.match(panel, /outcome === "silence"[\s\S]{0,140}voiceNoAmount/);
assert.equal(voiceErrorKey({ status: 503 }), "voiceUnavailable");
assert.equal(voiceErrorKey({ offline: true }), "voiceOffline");
assert.equal(voiceErrorKey({ silence: true }), "voiceSilence");

console.log("voice-record test passed");
