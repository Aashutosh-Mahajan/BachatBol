import type { Lang } from "./copy";
import drafted from "./i18n/signin.json" with { type: "json" };

/** Set to the account id when the account was opened with an email, so it can be opened again. */
const LOGIN_KEY = "bachatbol.login";

const en = {
  toggle: "Sign in with email",
  title: "Sign in",
  email: "Email",
  password: "Password",
  submit: "Sign in",
  cancel: "Cancel",
  wrong: "Wrong email or password.",
  tooMany: "Too many tries. Please wait an hour and try again.",
  off: "Sign-in is not available right now.",
  offline: "We could not connect. Please try again.",
  signOutTitle: "Sign out",
  signOutHint: "Your data stays in your account. Sign in again with your email to see it.",
  signOut: "Sign out on this phone",
};
const hi: typeof en = {
  toggle: "ईमेल से साइन इन करें",
  title: "साइन इन करें",
  email: "ईमेल",
  password: "पासवर्ड",
  submit: "साइन इन करें",
  cancel: "रद्द करें",
  wrong: "ईमेल या पासवर्ड गलत है।",
  tooMany: "बहुत बार कोशिश हो चुकी है। एक घंटे बाद फिर कोशिश करें।",
  off: "साइन इन अभी उपलब्ध नहीं है।",
  offline: "कनेक्ट नहीं हो सका। फिर कोशिश करें।",
  signOutTitle: "साइन आउट",
  signOutHint: "आपकी जानकारी आपके खाते में रहेगी। उसे देखने के लिए ईमेल से फिर साइन इन करें।",
  signOut: "इस फ़ोन पर साइन आउट करें",
};
// The nine newer languages were drafted by Sarvam and checked by translating them back.
// No fluent reader has read them yet, so the app marks those languages Beta.
export const LOGIN_COPY: Record<Lang, typeof en> = { "en-IN": en, "hi-IN": hi, ...drafted };

export function lt(lang: Lang, key: keyof typeof en): string {
  return LOGIN_COPY[lang][key];
}

/** status is undefined when the request never got an answer. */
export function loginError(status: number | undefined): keyof typeof en {
  if (status === 401 || status === 422) return "wrong";
  if (status === 429) return "tooMany";
  if (status === 404) return "off";
  return "offline";
}

export function rememberLogin(accountId: string) {
  localStorage.setItem(LOGIN_KEY, accountId);
}

export function forgetLogin() {
  localStorage.removeItem(LOGIN_KEY);
}

/** Only these accounts may be signed out: any other private account could be lost for good. */
export function openedWithEmail(accountId: string | null): boolean {
  return Boolean(accountId) && localStorage.getItem(LOGIN_KEY) === accountId;
}
