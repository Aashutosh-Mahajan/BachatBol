import demoSession from "@/mocks/DemoSession.basic.json";
import profileComplete from "@/mocks/Profile.complete.json";
import profileEmpty from "@/mocks/Profile.nothing_known.json";
import safeNormal from "@/mocks/SafeToSpend.normal.json";
import safeNeedIncome from "@/mocks/SafeToSpend.need_income_date.json";
import safeCovered from "@/mocks/SafeToSpend.essentials_covered.json";
import safeTight from "@/mocks/SafeToSpend.tight_month.json";
import safeStale from "@/mocks/SafeToSpend.stale_balance.json";
import safeTooOld from "@/mocks/SafeToSpend.balance_too_old.json";
import txRecent from "@/mocks/TransactionList.recent.json";
import txEmpty from "@/mocks/TransactionList.empty.json";
import txMerged from "@/mocks/TransactionDetail.merged.json";
import draftsOpen from "@/mocks/DraftList.open.json";
import captureCreated from "@/mocks/CaptureResult.created.json";
import captureMerged from "@/mocks/CaptureResult.merged_two_alerts.json";
import buySpare from "@/mocks/AffordabilityResponse.buy_spare_money.json";
import buyCaution from "@/mocks/AffordabilityResponse.buy_with_caution.json";
import buyEssential from "@/mocks/AffordabilityResponse.buy_essential_tight_month.json";
import waitNext from "@/mocks/AffordabilityResponse.wait_next_income.json";
import skip from "@/mocks/AffordabilityResponse.skip.json";
import skipEssential from "@/mocks/AffordabilityResponse.skip_essential_over_limit.json";
import askBalance from "@/mocks/AffordabilityResponse.ask_balance.json";
import speechText from "@/mocks/SpeechResponse.text_only.json";
import sentences from "@/mocks/sentences.json";
import { showDate } from "./dates";
import type {
  AffordabilityRequest,
  AffordabilityResponse,
  AccountExport,
  CaptureManual,
  CaptureResult,
  CaptureStatus,
  DemoSession,
  Profile,
  Draft,
  DraftConfirm,
  DraftList,
  SafeToSpend,
  SpeechResponse,
  Transaction,
  TransactionDetail,
  TransactionList,
} from "./contracts";
import type { Lang } from "./copy";
import type { SpokenSetup } from "./spokenSetup";
import { formatPaise, uuid } from "./format";

export type HomeCase =
  | "normal"
  | "need_income"
  | "essentials_covered"
  | "tight_month"
  | "stale"
  | "too_old"
  | "empty";

type MockState = {
  homeCase: HomeCase;
  transactions: Transaction[];
  drafts: Draft[];
  lastVerdict: AffordabilityResponse | null;
  idempotency: Record<string, unknown>;
  profile: Profile;
  accountOpen: boolean;
  voiceGranted: boolean;
  lastCapture: CaptureStatus | null;
};

const STATE_KEY = "bachatbol.mock";

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

function defaultState(): MockState {
  const recent = clone(txRecent) as TransactionList;
  const merged = clone(txMerged) as TransactionDetail;
  const items = recent.items.map((item) =>
    item.id === merged.transaction.id ? merged.transaction : item,
  );
  return {
    homeCase: "normal",
    transactions: items,
    drafts: clone((draftsOpen as DraftList).items),
    lastVerdict: null,
    idempotency: {},
    profile: clone(profileComplete) as Profile,
    accountOpen: false,
    voiceGranted: false,
    lastCapture: null,
  };
}

function loadState(): MockState {
  if (typeof window === "undefined") return defaultState();
  const raw = sessionStorage.getItem(STATE_KEY);
  if (!raw) {
    const state = defaultState();
    sessionStorage.setItem(STATE_KEY, JSON.stringify(state));
    return state;
  }
  const state = JSON.parse(raw) as MockState;
  if (!state.idempotency) state.idempotency = {};
  if (!state.profile) state.profile = clone(profileComplete) as Profile;
  if (state.accountOpen == null) state.accountOpen = false;
  if (state.voiceGranted == null) state.voiceGranted = false;
  if (state.lastCapture === undefined) state.lastCapture = null;
  return state;
}

function headerValue(init: RequestInit, name: string): string | null {
  const headers = init.headers;
  if (!headers) return null;
  if (typeof Headers !== "undefined" && headers instanceof Headers) return headers.get(name);
  if (Array.isArray(headers)) {
    const found = headers.find(([key]) => key.toLowerCase() === name.toLowerCase());
    return found ? found[1] : null;
  }
  const record = headers as Record<string, string>;
  return record[name] ?? record[name.toLowerCase()] ?? null;
}

function replayWrite<T>(state: MockState, key: string | null, compute: () => T): T {
  if (key && Object.prototype.hasOwnProperty.call(state.idempotency, key)) {
    return clone(state.idempotency[key]) as T;
  }
  const result = compute();
  if (key) state.idempotency[key] = result;
  saveState(state);
  return clone(result) as T;
}

function saveState(state: MockState) {
  sessionStorage.setItem(STATE_KEY, JSON.stringify(state));
}

export function resetMock(homeCase: HomeCase = "normal") {
  const state = defaultState();
  state.homeCase = homeCase;
  if (homeCase === "empty") state.transactions = clone((txEmpty as TransactionList).items);
  saveState(state);
}

export function setHomeCase(homeCase: HomeCase) {
  const state = loadState();
  state.homeCase = homeCase;
  if (homeCase === "empty") state.transactions = [];
  saveState(state);
}

function fill(template: string, fields: Record<string, string>): string {
  return template.replace(/\{(\w+)\}/g, (_, key: string) => fields[key] ?? "");
}

function sentence(id: string, lang: Lang, fields: Record<string, string> = {}): string {
  const table = sentences as unknown as {
    sentences: Record<string, { "en-IN": string; "hi-IN": string }>;
  };
  const row = table.sentences[id];
  if (!row) return "";
  return fill((row as Record<string, string>)[lang] ?? row["en-IN"], fields);
}

function homeMessage(safe: SafeToSpend, lang: Lang): string {
  if (safe.home_state === "need_info") {
    if (safe.missing.includes("fresh_balance")) return sentence("ask_fresh_balance", lang);
    if (safe.missing.includes("next_income_date")) return sentence("ask_next_income_date", lang);
    return sentence("ask_balance", lang);
  }
  if (safe.home_state === "essentials_covered") return sentence("home_essentials_covered", lang);
  if (safe.home_state === "tight_month" && safe.essentials_shortfall_paise != null && safe.daily_guide_paise != null) {
    return sentence("home_tight_month", lang, {
      short: formatPaise(safe.essentials_shortfall_paise, lang),
      guide: formatPaise(safe.daily_guide_paise, lang),
    });
  }
  if (safe.safe_today_paise === 0) return sentence("home_nothing_left", lang);
  if (safe.safe_today_paise != null) {
    return sentence("home_safe_today", lang, { safe: formatPaise(safe.safe_today_paise, lang) });
  }
  return safe.message_text;
}

function localizeSafe(safe: SafeToSpend, lang: Lang): SafeToSpend {
  return { ...safe, message_text: homeMessage(safe, lang) };
}

function pickSafe(homeCase: HomeCase): SafeToSpend {
  if (homeCase === "need_income") return clone(safeNeedIncome) as SafeToSpend;
  if (homeCase === "essentials_covered") return clone(safeCovered) as SafeToSpend;
  if (homeCase === "tight_month") return clone(safeTight) as SafeToSpend;
  if (homeCase === "stale") return clone(safeStale) as SafeToSpend;
  if (homeCase === "too_old") return clone(safeTooOld) as SafeToSpend;
  return clone(safeNormal) as SafeToSpend;
}

function localizeBuy(response: AffordabilityResponse, lang: Lang, item: string): AffordabilityResponse {
  const price = formatPaise(response.price_paise, lang);
  let reply = response.reply_text;
  if (response.verdict === "ASK") {
    if (response.missing.includes("fresh_balance")) reply = sentence("ask_fresh_balance", lang);
    else if (response.missing.includes("next_income_date")) reply = sentence("ask_next_income_date", lang);
    else reply = sentence("ask_balance", lang);
  } else if (response.reason_code === "within_essential_limit") {
    reply = sentence("buy_essential", lang, { item, price });
  } else if (response.reason_code === "over_essential_limit" && response.essential_limit_today_paise != null) {
    reply = sentence("essential_over_limit", lang, {
      limit: formatPaise(response.essential_limit_today_paise, lang),
    });
  } else if (response.reason_code === "fits_spare_money" && response.essentials_set_aside_paise != null) {
    reply = sentence("buy_spare_money", lang, {
      item,
      price,
      essentials: formatPaise(response.essentials_set_aside_paise, lang),
    });
    if (response.safe_today_paise != null && response.safe_today_after_paise != null) {
      reply += " " + sentence("buy_effect", lang, {
        before: formatPaise(response.safe_today_paise, lang),
        after: formatPaise(response.safe_today_after_paise, lang),
      });
    }
    if (response.caution && response.left_after_paise != null) {
      reply += " " + sentence("buy_caution", lang, { left: formatPaise(Math.max(0, response.left_after_paise), lang) });
    }
  } else if (response.reason_code === "within_safe_today") {
    reply = sentence("buy_within_today", lang, { item, price });
  } else if (response.verdict === "WAIT" && response.wait_until) {
    const date = showDate(new Date(response.wait_until + "T00:00:00+05:30"), lang, { month: "long" }, "Asia/Kolkata");
    reply = response.wait_is_estimate
      ? sentence("wait_next_income", lang, { item, price, date })
      : sentence("wait_until", lang, { item, price, date });
  } else if (response.verdict === "SKIP") {
    reply = sentence("skip", lang, { item, price });
  }
  return { ...response, reply_text: reply, coach_text: null };
}

function matchAffordability(req: AffordabilityRequest, homeCase: HomeCase): AffordabilityResponse {
  if (homeCase === "need_income" || homeCase === "too_old") {
    const ask = clone(askBalance) as AffordabilityResponse;
    ask.price_paise = req.price_paise;
    ask.essential = req.essential;
    ask.missing = homeCase === "too_old" ? ["fresh_balance"] : ["next_income_date"];
    return ask;
  }
  if (req.essential && req.price_paise === 25000) return clone(buyEssential) as AffordabilityResponse;
  if (req.essential && req.price_paise === 30000) return clone(skipEssential) as AffordabilityResponse;
  if (req.price_paise === 200000) return clone(buySpare) as AffordabilityResponse;
  if (req.price_paise === 1800000) return clone(buyCaution) as AffordabilityResponse;
  if (req.price_paise === 2000000 || req.price_paise === 2500000) return clone(waitNext) as AffordabilityResponse;
  if (req.price_paise === 9000000) return clone(skip) as AffordabilityResponse;
  throw Object.assign(new Error("SAMPLE_PRICE"), { status: 400 });
}

const ACCOUNT_TOKEN = "account-token-not-real";

function bearerToken(init: RequestInit): string | null {
  const header = headerValue(init, "Authorization");
  if (!header) return null;
  const match = /^Bearer\s+(.+)$/i.exec(header);
  return match ? match[1] : null;
}

function rejectClosedAccount(state: MockState, init: RequestInit) {
  if (bearerToken(init) === ACCOUNT_TOKEN && !state.accountOpen) {
    throw Object.assign(new Error("UNAUTHORIZED"), { status: 401 });
  }
}

export async function mockFetch(path: string, init: RequestInit = {}, lang: Lang): Promise<unknown> {
  await new Promise((resolve) => setTimeout(resolve, 180));
  const method = (init.method ?? "GET").toUpperCase();
  const state = loadState();

  if (path === "/demo/session" && method === "POST") {
    const keepOpen = state.accountOpen;
    const keepProfile = state.profile;
    resetMock("normal");
    if (keepOpen) {
      const next = loadState();
      next.accountOpen = true;
      next.profile = keepProfile;
      saveState(next);
    }
    return clone(demoSession) as DemoSession;
  }

  if (path === "/account/login" && method === "POST") {
    const body = JSON.parse(String(init.body ?? "{}")) as { email?: string; password?: string };
    const email = (body.email ?? "").trim().toLowerCase();
    const allowed = [
      "asha@bachatbol.test",
      "ravi@bachatbol.test",
      "meera@bachatbol.test",
      "kabir@bachatbol.test",
      "nisha@bachatbol.test",
    ];
    if (!allowed.includes(email) || !body.password) {
      throw Object.assign(new Error("UNAUTHENTICATED"), { status: 401 });
    }
    state.accountOpen = true;
    saveState(state);
    return {
      account_id: "00000000-0000-4000-8000-000000000099",
      token: "account-token-not-real",
      is_demo: false,
      warning: "This account keeps its own numbers.",
    };
  }

  if (path === "/account" && method === "POST") {
    return replayWrite(state, headerValue(init, "Idempotency-Key"), () => {
      state.homeCase = "need_income";
      state.transactions = [];
      state.drafts = [];
      state.profile = clone(profileEmpty) as Profile;
      state.accountOpen = true;
      saveState(state);
      return {
        account_id: "00000000-0000-4000-8000-000000000099",
        token: "account-token-not-real",
        is_demo: false,
        warning: "A lost token cannot be recovered.",
      };
    });
  }

  if (!(path === "/account" && method === "POST")) rejectClosedAccount(state, init);

  if (path === "/account" && method === "DELETE") {
    if (!state.accountOpen) throw Object.assign(new Error("UNAUTHORIZED"), { status: 401 });
    state.accountOpen = false;
    state.profile = clone(profileEmpty) as Profile;
    state.transactions = [];
    saveState(state);
    return null;
  }

  if (path === "/profile" && method === "GET") {
    return clone(state.profile) as Profile;
  }

  if (path === "/profile" && method === "PUT") {
    const body = JSON.parse(String(init.body ?? "{}")) as Profile;
    state.profile = body;
    if (body.balance_paise != null && body.next_income_date && body.daily_essentials_paise != null) {
      state.homeCase = "normal";
    }
    saveState(state);
    return clone(state.profile) as Profile;
  }

  if (path.startsWith("/safe-to-spend")) {
    return localizeSafe(pickSafe(state.homeCase), lang);
  }

  if (path === "/transactions" && method === "GET") {
    return { items: state.transactions.filter((item) => !item.deleted_at) } satisfies TransactionList;
  }

  if (path === "/export" && method === "GET") {
    return {
      exported_at: new Date().toISOString(),
      profile: state.profile,
      transactions: state.transactions.filter((item) => !item.deleted_at),
      drafts: state.drafts.filter((draft) => draft.status === "open"),
      bills: [],
      goals: [],
    } satisfies AccountExport;
  }

  const detailMatch = path.match(/^\/transactions\/([^/]+)$/);
  if (detailMatch && method === "GET") {
    const tx = state.transactions.find((item) => item.id === detailMatch[1]);
    if (!tx) throw Object.assign(new Error("NOT_FOUND"), { status: 404 });
    if (tx.evidence_count > 1) return clone(txMerged) as TransactionDetail;
    return {
      transaction: tx,
      evidence: [
        {
          id: uuid(),
          transaction_id: tx.id,
          capture_id: uuid(),
          source: tx.source,
          source_app: null,
          ref_id: tx.ref_id,
          event_time: tx.event_time,
          confidence: tx.confidence,
        },
      ],
    } satisfies TransactionDetail;
  }

  if (detailMatch && (method === "PUT" || method === "DELETE")) {
    const tx = state.transactions.find((item) => item.id === detailMatch[1] && !item.deleted_at);
    if (!tx) throw Object.assign(new Error("NOT_FOUND"), { status: 404 });
    if (headerValue(init, "If-Match") !== String(tx.version)) {
      throw Object.assign(new Error("VERSION_CONFLICT"), { status: 409 });
    }
    if (method === "PUT") Object.assign(tx, JSON.parse(String(init.body)) as CaptureManual);
    else tx.deleted_at = new Date().toISOString();
    tx.version += 1;
    saveState(state);
    return method === "PUT" ? ({ transaction: tx, evidence: [] } satisfies TransactionDetail) : null;
  }

  const undoMatch = path.match(/^\/transactions\/([^/]+)\/undo$/);
  if (undoMatch && method === "POST") {
    return replayWrite(state, headerValue(init, "Idempotency-Key"), () => {
      const tx = state.transactions.find((item) => item.id === undoMatch[1]);
      if (!tx) throw Object.assign(new Error("NOT_FOUND"), { status: 404 });
      tx.deleted_at = "2026-12-26T09:20:00+05:30";
      tx.version += 1;
      saveState(state);
      return {
        transaction: tx,
        evidence: [],
      } satisfies TransactionDetail;
    });
  }

  const splitMatch = path.match(/^\/transactions\/([^/]+)\/split$/);
  if (splitMatch && method === "POST") {
    return replayWrite(state, headerValue(init, "Idempotency-Key"), () => {
      const tx = state.transactions.find((item) => item.id === splitMatch[1]);
      if (!tx) throw Object.assign(new Error("NOT_FOUND"), { status: 404 });
      tx.evidence_count = 1;
      tx.version += 1;
      const copyTx: Transaction = {
        ...tx,
        id: uuid(),
        evidence_count: 1,
        merchant: tx.merchant,
      };
      state.transactions = [copyTx, ...state.transactions];
      saveState(state);
      return { items: state.transactions.filter((item) => !item.deleted_at) } satisfies TransactionList;
    });
  }

  if (path === "/captures/manual" && method === "POST") {
    return replayWrite(state, headerValue(init, "Idempotency-Key"), () => {
      const body = JSON.parse(String(init.body ?? "{}")) as CaptureManual;
      const created = clone(captureCreated) as CaptureResult;
      const tx: Transaction = {
        id: uuid(),
        version: 1,
        txn_type: body.txn_type,
        direction: body.direction,
        status: "success",
        amount_paise: body.amount_paise,
        merchant: body.merchant,
        category: body.category,
        essential: body.essential,
        ref_id: null,
        account_last4: body.account_last4,
        event_time: body.event_time,
        source: "manual",
        confidence: 1,
        evidence_count: 1,
        is_demo: true,
        deleted_at: null,
      };
      created.capture_id = uuid();
      created.reason = "user_entered";
      created.transaction = tx;
      created.undo_until = "2026-12-26T09:25:04+05:30";
      state.transactions = [tx, ...state.transactions];
      saveState(state);
      return created;
    });
  }

  if (path === "/drafts" && method === "GET") {
    return { items: state.drafts.filter((draft) => draft.status === "open") } satisfies DraftList;
  }

  const confirmMatch = path.match(/^\/drafts\/([^/]+)\/confirm$/);
  if (confirmMatch && method === "POST") {
    return replayWrite(state, headerValue(init, "Idempotency-Key"), () => {
      const draft = state.drafts.find((item) => item.id === confirmMatch[1]);
      if (!draft) throw Object.assign(new Error("NOT_FOUND"), { status: 404 });
      const body = JSON.parse(String(init.body ?? "{}")) as DraftConfirm;
      draft.status = "confirmed";
      const created = clone(captureCreated) as CaptureResult;
      created.transaction = {
        id: uuid(),
        version: 1,
        txn_type: body.final.txn_type,
        direction: body.final.direction,
        status: "success",
        amount_paise: body.final.amount_paise,
        merchant: body.final.merchant,
        category: body.final.category,
        essential: body.final.essential,
        ref_id: null,
        account_last4: body.final.account_last4,
        event_time: body.final.event_time,
        source: "manual",
        confidence: 1,
        evidence_count: 1,
        is_demo: true,
        deleted_at: null,
      };
      if (created.transaction) state.transactions = [created.transaction, ...state.transactions];
      saveState(state);
      return created;
    });
  }

  const rejectMatch = path.match(/^\/drafts\/([^/]+)\/reject$/);
  if (rejectMatch && method === "POST") {
    return replayWrite(state, headerValue(init, "Idempotency-Key"), () => {
      const draft = state.drafts.find((item) => item.id === rejectMatch[1]);
      if (draft) draft.status = "rejected";
      saveState(state);
      return null;
    });
  }

  if (path === "/affordability" && method === "POST") {
    return replayWrite(state, headerValue(init, "Idempotency-Key"), () => {
      const body = JSON.parse(String(init.body ?? "{}")) as AffordabilityRequest;
      const matched = matchAffordability(body, state.homeCase);
      matched.essential = body.essential;
      matched.price_paise = body.price_paise;
      const localized = localizeBuy(matched, lang, body.item);
      state.lastVerdict = localized;
      saveState(state);
      return localized;
    });
  }

  if (path === "/consents" && method === "POST") {
    const body = JSON.parse(String(init.body ?? "{}")) as { purpose?: string; granted?: boolean };
    if (body.purpose === "sarvam_voice") state.voiceGranted = Boolean(body.granted);
    saveState(state);
    return null;
  }

  if (path === "/captures/voice" && method === "POST") {
    return replayWrite(state, headerValue(init, "Idempotency-Key"), () => {
      if (!state.voiceGranted) {
        throw Object.assign(new Error("CONSENT_REQUIRED"), { status: 403 });
      }
      const form = init.body;
      const file = form instanceof FormData ? form.get("file") : null;
      const size = file instanceof Blob ? file.size : 0;
      const captureId = uuid();
      if (size < 800) {
        const empty = { capture_id: captureId, state: "done", results: [] } satisfies CaptureStatus;
        state.lastCapture = empty;
        saveState(state);
        return empty;
      }
      const draft: Draft = {
        id: uuid(),
        version: 1,
        proposed: {
          txn_type: "spend",
          direction: "debit",
          amount_paise: 18000,
          original_amount_minor: null,
          original_currency: null,
          merchant: "Chai stall",
          category: "food",
          essential: false,
          account_last4: null,
          event_time: "2026-12-26T09:15:00+05:30",
        },
        missing: [],
        reason: "low_confidence",
        possible_duplicate_of: null,
        status: "open",
      };
      state.drafts = [draft, ...state.drafts];
      saveState(state);
      const result: CaptureResult = {
        capture_id: captureId,
        outcome: "review",
        reason: "needs_review",
        transaction: null,
        draft,
        undo_until: null,
      };
      const done = { capture_id: captureId, state: "done", results: [result] } satisfies CaptureStatus;
      state.lastCapture = done;
      saveState(state);
      return done;
    });
  }

  if (path === "/setup/voice" && method === "POST") {
    if (!state.voiceGranted) throw Object.assign(new Error("CONSENT_REQUIRED"), { status: 403 });
    const month = new Date(Date.now() + 32 * 86_400_000).toISOString().slice(0, 7);
    return {
      income: { next_income_paise: 5000000, next_income_date: `${month}-01` },
      bills: [{ name: "Rent", amount_paise: 800000, due_date: `${month}-05`, repeats: "monthly" }],
      goals: [{ name: "Phone", target_paise: 2000000, target_date: null, set_aside_per_cycle_paise: null }],
    } satisfies SpokenSetup;
  }

  const captureMatch = path.match(/^\/captures\/([^/]+)$/);
  if (captureMatch && method === "GET") {
    if (state.lastCapture?.capture_id === captureMatch[1]) return state.lastCapture;
    throw Object.assign(new Error("NOT_FOUND"), { status: 404 });
  }

  if (path === "/speech" && method === "POST") {
    const speech = clone(speechText) as SpeechResponse;
    speech.language = lang;
    speech.text = state.lastVerdict?.reply_text ?? speech.text;
    speech.audio_url = null;
    speech.audio_error = "SARVAM_UNAVAILABLE";
    return speech;
  }

  if (path === "/captures/notification" && method === "POST") {
    return replayWrite(state, headerValue(init, "Idempotency-Key"), () => clone(captureMerged) as CaptureResult);
  }

  throw Object.assign(new Error("NOT_FOUND"), { status: 404 });
}
