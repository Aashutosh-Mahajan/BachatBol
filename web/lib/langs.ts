import type { Lang } from "./copy";

export const LANGS: Lang[] = [
  "en-IN",
  "hi-IN",
  "bn-IN",
  "ta-IN",
  "te-IN",
  "kn-IN",
  "ml-IN",
  "mr-IN",
  "gu-IN",
  "pa-IN",
  "od-IN",
];

export const LANG_NATIVE: Record<Lang, string> = {
  "en-IN": "English",
  "hi-IN": "हिन्दी",
  "bn-IN": "বাংলা",
  "ta-IN": "தமிழ்",
  "te-IN": "తెలుగు",
  "kn-IN": "ಕನ್ನಡ",
  "ml-IN": "മലയാളം",
  "mr-IN": "मराठी",
  "gu-IN": "ગુજરાતી",
  "pa-IN": "ਪੰਜਾਬੀ",
  "od-IN": "ଓଡ଼ିଆ",
};

export const LANG_HTML: Record<Lang, string> = {
  "en-IN": "en",
  "hi-IN": "hi",
  "bn-IN": "bn",
  "ta-IN": "ta",
  "te-IN": "te",
  "kn-IN": "kn",
  "ml-IN": "ml",
  "mr-IN": "mr",
  "gu-IN": "gu",
  "pa-IN": "pa",
  "od-IN": "or",
};

const FONT_FILE: Record<Lang, string | null> = {
  "en-IN": null,
  "hi-IN": "anek-devanagari",
  "bn-IN": "anek-bangla",
  "ta-IN": "anek-tamil",
  "te-IN": "anek-telugu",
  "kn-IN": "anek-kannada",
  "ml-IN": "anek-malayalam",
  "mr-IN": "anek-devanagari",
  "gu-IN": "anek-gujarati",
  "pa-IN": "anek-gurmukhi",
  "od-IN": "anek-odia",
};

export function isLang(value: string | null | undefined): value is Lang {
  return !!value && (LANGS as string[]).includes(value);
}

export function isBeta(lang: Lang): boolean {
  return lang !== "en-IN" && lang !== "hi-IN";
}

/** First visit: match the device language, otherwise English. */
export function deviceLang(languages: readonly string[] = []): Lang {
  for (const raw of languages) {
    const lower = raw.toLowerCase();
    const prefix = lower.split("-")[0];
    const mapped = prefix === "or" ? "od" : prefix;
    const code = `${mapped}-IN`;
    if (isLang(code)) return code;
  }
  return "en-IN";
}

export function fontHref(lang: Lang): string | null {
  const file = FONT_FILE[lang];
  return file ? `/fonts/${file}.css` : null;
}
