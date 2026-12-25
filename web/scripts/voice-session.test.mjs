import assert from "node:assert/strict";
import {
  captureVoiceOutcome,
  stopMediaTracks,
  voiceSendAllowed,
  voiceSessionId,
} from "../lib/voiceSession.ts";

assert.equal(voiceSessionId("tok-a", "acct-a", false), "private:acct-a:tok-a");
assert.equal(voiceSessionId("tok-d", null, true), "demo:none:tok-d");
assert.equal(voiceSessionId(null, "acct-a", false), null);

const base = {
  originToken: "private-token",
  currentToken: "private-token",
  cancelled: false,
  live: true,
  seq: 1,
  currentSeq: 1,
};
assert.equal(voiceSendAllowed(base), true);
assert.equal(voiceSendAllowed({ ...base, live: false }), false);
assert.equal(voiceSendAllowed({ ...base, cancelled: true }), false);
assert.equal(voiceSendAllowed({ ...base, currentSeq: 2 }), false);
assert.equal(voiceSendAllowed({ ...base, currentToken: "demo-token" }), false);

assert.equal(captureVoiceOutcome({ capture_id: "c1", state: "processing", results: [] }), "processing");
assert.equal(captureVoiceOutcome({ capture_id: "c1", state: "failed", results: [] }), "failed");
assert.equal(captureVoiceOutcome({ capture_id: "c1", state: "done", results: [] }), "silence");
assert.equal(
  captureVoiceOutcome({
    capture_id: "c1",
    state: "done",
    results: [{ capture_id: "c1", outcome: "review", reason: "needs_review", transaction: null, draft: { id: "d1" }, undo_until: null }],
  }),
  "drafts",
);

function fakeTrack() {
  return {
    stopped: false,
    readyState: "live",
    stop() {
      this.stopped = true;
      this.readyState = "ended";
    },
  };
}

async function simulate(kind) {
  const posts = [];
  let seq = 0;
  let live = true;
  let cancelled = false;
  let token = "private-token";
  let starting = false;
  const tracks = [];

  async function start(delayMs) {
    if (starting) return;
    starting = true;
    cancelled = false;
    const mySeq = ++seq;
    const origin = token;
    const track = fakeTrack();
    tracks.push(track);
    await new Promise((resolve) => setTimeout(resolve, delayMs));
    const allowed = voiceSendAllowed({
      originToken: origin,
      currentToken: token,
      cancelled,
      live,
      seq: mySeq,
      currentSeq: seq,
    });
    if (!allowed) {
      track.stop();
      starting = false;
      return;
    }
    starting = false;
    return { mySeq, origin, track };
  }

  function abort() {
    cancelled = true;
    seq += 1;
    starting = false;
    tracks.forEach((track) => track.stop());
  }

  async function finish(session) {
    if (!session) return;
    if (
      !voiceSendAllowed({
        originToken: session.origin,
        currentToken: token,
        cancelled,
        live,
        seq: session.mySeq,
        currentSeq: seq,
      })
    ) {
      return;
    }
    posts.push(token);
  }

  if (kind === "delayed-unmount") {
    const pending = start(30);
    live = false;
    abort();
    await pending;
  } else if (kind === "cancel-restart") {
    const first = await start(0);
    abort();
    const second = await start(0);
    await finish(first);
    await finish(second);
    abort();
  } else if (kind === "private-to-demo") {
    const pending = start(30);
    token = "demo-token";
    abort();
    await pending;
  }

  return { posts, tracksStopped: tracks.every((track) => track.stopped) };
}

for (const kind of ["delayed-unmount", "cancel-restart", "private-to-demo"]) {
  const result = await simulate(kind);
  assert.equal(result.posts.length, kind === "cancel-restart" ? 1 : 0, kind);
  assert.equal(result.tracksStopped, true, kind);
}

const leftover = fakeTrack();
stopMediaTracks({ getTracks: () => [leftover] });
assert.equal(leftover.stopped, true);

console.log("voice-session test passed");
