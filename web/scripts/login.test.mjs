import assert from "node:assert/strict";
import { LOGIN_COPY, forgetLogin, loginError, lt, openedWithEmail, rememberLogin } from "../lib/login.ts";
import { LANGS } from "../lib/langs.ts";
import { legalLinks } from "../lib/legal.ts";

const store = new Map();
globalThis.localStorage = {
  getItem: (k) => store.get(k) ?? null,
  setItem: (k, v) => store.set(k, v),
  removeItem: (k) => store.delete(k),
};

assert.deepEqual([401, 422, 429, 404, 503, undefined].map(loginError), ["wrong", "wrong", "tooMany", "off", "offline", "offline"]);
assert.deepEqual(Object.keys(LOGIN_COPY["hi-IN"]), Object.keys(LOGIN_COPY["en-IN"]));

// Every language has its own sign-in texts and link names, in its own script.
const texts = Object.keys(LOGIN_COPY["en-IN"]);
for (const lang of LANGS) {
  if (lang === "en-IN") continue;
  const links = legalLinks(lang);
  for (const value of [...texts.map((key) => lt(lang, key)), links.privacy, links.remove]) {
    assert.ok(value, `${lang} misses a sign-in text`);
    assert.doesNotMatch(value, /[A-Za-z]/, `${lang}: ${value}`);
  }
}

// A private account that was not opened with an email must never offer Sign out.
assert.equal(openedWithEmail(null), false);
assert.equal(openedWithEmail("a"), false);
rememberLogin("a");
assert.equal(openedWithEmail("a"), true);
assert.equal(openedWithEmail("b"), false);
forgetLogin();
assert.equal(openedWithEmail("a"), false);
console.log("login: errors, texts and sign-out rule pass");
