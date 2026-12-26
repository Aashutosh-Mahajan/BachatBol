// Runs the real lib/api.ts and lib/session.ts with a pretend browser, server and second tab.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import ts from "typescript";

const TOKEN = "bachatbol.token";
const lib = new URL("../lib/", import.meta.url);

function openTab({ mock = false } = {}) {
  const store = new Map([[TOKEN, "A"], ["bachatbol.demo", "0"], ["bachatbol.private.token", "A"]]);
  const tab = { store, sent: [], moves: [], afterTokenRead: null, reply: () => ({ status: 200 }) };
  const storage = {
    getItem: (key) => {
      const value = store.get(key) ?? null;
      if (key === TOKEN && tab.afterTokenRead) {
        const change = tab.afterTokenRead;
        tab.afterTokenRead = null;
        change();
      }
      return value;
    },
    setItem: (key, value) => void store.set(key, String(value)),
    removeItem: (key) => void store.delete(key),
  };
  const window = {
    location: { pathname: "/setup/", reload: () => tab.moves.push("reload"), replace: (to) => tab.moves.push(to) },
    dispatchEvent: () => true,
  };
  const answer = async (headers) => {
    tab.sent.push(headers.Authorization);
    return tab.reply();
  };
  const fetch = async (_url, init) => {
    const { status } = await answer(init.headers);
    return { status, ok: status < 400, json: async () => ({}) };
  };
  const mockFetch = async (_path, init) => {
    const { status } = await answer(init.headers);
    if (status >= 400) throw Object.assign(new Error("refused"), { status });
    return {};
  };
  const stubs = { "./mock": { mockFetch }, "./native": { nativeLogout: () => {} } };
  const loaded = {};
  const load = (name) => {
    if (stubs[name]) return stubs[name];
    if (loaded[name]) return loaded[name];
    const source = readFileSync(new URL(`${name}.ts`, lib), "utf8");
    const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } });
    const exports = (loaded[name] = {});
    const process = { env: mock ? {} : { NEXT_PUBLIC_API_BASE: "https://api.test" } };
    new Function("exports", "require", "window", "localStorage", "sessionStorage", "fetch", "process", outputText)(
      exports, load, window, storage, { setItem: () => {} }, fetch, process,
    );
    return exports;
  };
  const { api, apiForm } = load("./api");
  tab.session = load("./session");
  tab.calls = {
    api: () => api("/profile", { method: "PUT", body: {}, lang: "en-IN" }),
    apiForm: () => apiForm("/setup/voice", { form: {}, lang: "en-IN", idempotencyKey: "k" }),
  };
  return tab;
}

const settle = () => new Promise((resolve) => setTimeout(resolve, 5));

for (const mock of [false, true]) {
  for (const kind of ["api", "apiForm"]) {
    const name = `${kind}${mock ? " in sample mode" : ""}`;

    const usual = openTab({ mock });
    await usual.calls[kind]();
    assert.deepEqual(usual.sent, ["Bearer A"], name);

    const stale = openTab({ mock });
    stale.store.set(TOKEN, "B");
    void stale.calls[kind]();
    await settle();
    assert.deepEqual(stale.sent, [], `${name}: a stale tab sends nothing`);
    assert.deepEqual(stale.moves, ["reload"], name);

    const race = openTab({ mock });
    race.afterTokenRead = () => race.store.set(TOKEN, "B");
    void race.calls[kind]();
    await settle();
    assert.equal(race.sent.includes("Bearer B"), false, `${name}: a switch right after the check never uses B`);

    const late = openTab({ mock });
    let refuse;
    late.reply = () => new Promise((resolve) => (refuse = () => resolve({ status: 401 })));
    const pending = late.calls[kind]();
    await settle();
    late.session.setSession("B", false, "acct-b");
    refuse();
    await assert.rejects(pending);
    assert.equal(late.store.get(TOKEN), "B", `${name}: a late 401 for A keeps B signed in`);
    assert.deepEqual(late.moves, [], name);

    const expired = openTab({ mock });
    expired.reply = () => ({ status: 401 });
    await assert.rejects(expired.calls[kind]());
    assert.equal(expired.store.has(TOKEN), false, `${name}: this session's own 401 still signs out`);
    assert.deepEqual(expired.moves, ["/"], name);
  }
}

console.log("other-tab test passed");
