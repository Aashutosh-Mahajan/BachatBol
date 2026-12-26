import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { t } from "../lib/copy.ts";

const kept = new Map();
globalThis.window = globalThis;
globalThis.localStorage = {
  getItem: (key) => kept.get(key) ?? null,
  setItem: (key, value) => {
    if (value.length > 5_000_000) throw new Error("full");
    kept.set(key, value);
  },
  removeItem: (key) => kept.delete(key),
};
const own = await import("../lib/ownVoice.ts");
const grants = await import("../lib/consentGrants.ts");
const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");

// The WAV is 16-bit mono and always under Sarvam's 15 seconds.
const rate = own.OWN_VOICE_RATE;
const tone = (seconds) => Float32Array.from({ length: seconds * rate }, (_, i) => Math.sin(i / 10) / 4);
const wav = own.encodeWav(tone(16), rate);
const view = new DataView(wav.buffer);
assert.equal(String.fromCharCode(...wav.subarray(0, 4), ...wav.subarray(8, 12)), "RIFFWAVE");
assert.deepEqual([view.getUint16(22, true), view.getUint32(24, true), view.getUint16(34, true)], [1, rate, 16]);
assert.equal(view.getUint32(40, true), wav.length - 44);
assert.ok((wav.length - 44) / 2 / rate < 15);
assert.ok(wav.length < 1_000_000, "the server's limit");
assert.deepEqual([...own.encodeWav(Float32Array.from([2, -2]), rate).subarray(44)], [255, 127, 1, 128], "loud sound is clipped");
assert.deepEqual(own.fromBase64(own.toBase64(wav)), wav);

assert.equal(own.ownVoiceProblem(tone(12), rate), null);
assert.equal(own.ownVoiceProblem(tone(5), rate), "ownVoiceShort");
assert.equal(own.ownVoiceProblem(new Float32Array(12 * rate), rate), "ownVoiceSilence");

// One account cannot use another one's clip, and leaving deletes it.
assert.equal(own.saveOwnVoice(null, "abc"), false);
assert.equal(own.saveOwnVoice("private:a", "abc"), true);
assert.equal(own.loadOwnVoice("private:a"), "abc");
assert.equal(own.loadOwnVoice("private:b"), null);
assert.equal(own.loadOwnVoice(null), null);
assert.equal(own.saveOwnVoice("private:a", "x".repeat(5_000_001)), false, "a full browser says no");
kept.set(grants.OWN_VOICE_KEY, "broken");
assert.equal(own.loadOwnVoice("private:a"), null);

// Agreeing to voice capture is not agreeing to this.
grants.rememberVoiceGrant("private:a");
assert.equal(grants.voiceGrantedFor("private:a", "sarvam_own_voice"), false);
grants.rememberVoiceGrant("private:a", "sarvam_own_voice");
grants.forgetVoiceGrant("private:a", "sarvam_own_voice");
assert.equal(grants.voiceGrantedFor("private:a"), true);
grants.rememberVoiceGrant("private:a", "sarvam_own_voice");
own.saveOwnVoice("private:a", "abc");
grants.clearGrants();
assert.equal(own.loadOwnVoice("private:a"), null);
assert.equal(grants.voiceGrantedFor("private:a", "sarvam_own_voice"), false);

// Every message exists in English and Hindi.
const recorder = read("../lib/useVoiceClip.ts");
const panel = read("../components/OwnVoice.tsx");
const keys = new Set([...recorder.matchAll(/"(voice[A-Z]\w+)"/g)].map((m) => own.ownVoiceKey(m[1])));
for (const m of panel.matchAll(/"(ownVoice[A-Z]\w+)"/g)) keys.add(m[1]);
for (const m of read("../lib/ownVoice.ts").matchAll(/"(ownVoice[A-Z]\w+)"/g)) keys.add(m[1]);
for (const name of ["Blocked", "NoMic", "Unavailable", "Failed"]) keys.add(`ownVoice${name}`);
keys.add("consentOff_sarvam_own_voice");
for (const key of keys) {
  assert.notEqual(t("en-IN", key), key, `${key} has no English text`);
  assert.notEqual(t("hi-IN", key), t("en-IN", key), `${key} has no Hindi text`);
}

assert.match(read("../app/goals/screen.tsx"), /process\.env\.NEXT_PUBLIC_OWN_VOICE === "1"/, "off unless the build turns it on");
assert.match(panel, /disabled=\{!mine\}/, "the person says it is their own voice first");
assert.doesNotMatch(panel, /type="file"/, "only a live recording");

// The privacy page talks about it exactly when the build has it.
const { PRIVACY } = await import("../lib/legal.ts");
const says = (doc) => doc.sections.flatMap((s) => s.body).filter((p) => /own voice|अपनी आवाज़ में याद/.test(p)).length;
const expected = process.env.NEXT_PUBLIC_OWN_VOICE === "1" ? 1 : 0;
assert.deepEqual([says(PRIVACY.en), says(PRIVACY.hi)], [expected, expected]);
console.log("own-voice test passed");
