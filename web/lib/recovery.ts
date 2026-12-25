import type { Lang } from "./copy";

export interface RecoveryCodeResponse {
  recovery_code: string;
}

// 26 Crockford Base32 characters (no I, L, O, U; 130 bits), grouped XXXXX-XXXXX-XXXXX-XXXXX-XXXXXX.
const RECOVERY_CODE_RE = /^[0-9A-HJKMNP-TV-Z]{26}$/;

export function normalizeRecoveryCode(raw: string): string {
  return raw.replace(/[\s-]+/g, "").toUpperCase();
}

export function formatRecoveryCode(raw: string): string {
  const clean = normalizeRecoveryCode(raw);
  if (clean.length !== 26) return clean;
  return [
    clean.slice(0, 5),
    clean.slice(5, 10),
    clean.slice(10, 15),
    clean.slice(15, 20),
    clean.slice(20, 26),
  ].join("-");
}

export function isValidRecoveryCodeFormat(raw: string): boolean {
  return RECOVERY_CODE_RE.test(normalizeRecoveryCode(raw));
}

export const RECOVERY_COPY = {
  "en-IN": {
    cardTitle: "Save your recovery code",
    cardHint:
      "This code is shown only once. If you lose this phone or clear your browser, use it to move your account back. Keep it somewhere private.",
    copyBtn: "Copy code",
    copied: "Copied",
    copyFailed: "Could not copy automatically. Select the code and copy it.",
    savedBtn: "I saved it",
    loading: "Getting your recovery code...",
    errorGeneric: "Could not create a recovery code right now. Try again in Settings.",
    startToggle: "Use my recovery code",
    startTitle: "Move your account here",
    startHint:
      "Enter the recovery code you saved earlier. Your old device key will stop working right away.",
    startPlaceholder: "Paste recovery code",
    startSubmit: "Recover account",
    startCancel: "Cancel",
    startInvalid: "Enter the full recovery code you saved.",
    startFailed: "That recovery code did not work or was already used.",
    recoveredTitle: "Account moved — save a new recovery code",
    recoveredHint: "Your old recovery code has been used up and your old device key is turned off.",
    settingsTitle: "Recovery code",
    settingsHint:
      "Create a new one-time code to move your account to another phone. Creating a new one stops your previous code.",
    settingsBtn: "Get new recovery code",
    settingsSaved: "Saved. Keep this code private.",
  },
  "hi-IN": {
    cardTitle: "अपना रिकवरी कोड सहेजें",
    cardHint:
      "यह कोड केवल एक बार दिखेगा। फोन खो जाए या ब्राउज़र साफ हो जाए तो खाता वापस लाने के लिए इसे निजी जगह पर रखें।",
    copyBtn: "कोड कॉपी करें",
    copied: "कॉपी हो गया",
    copyFailed: "अपने आप कॉपी नहीं हुआ। कोड चुनकर कॉपी करें।",
    savedBtn: "मैंने सहेज लिया",
    loading: "रिकवरी कोड बन रहा है...",
    errorGeneric: "अभी रिकवरी कोड नहीं बन सका। सेटिंग्स में दोबारा कोशिश करें।",
    startToggle: "मेरा रिकवरी कोड इस्तेमाल करें",
    startTitle: "अपना खाता यहाँ लाएँ",
    startHint:
      "पहले सहेजा हुआ रिकवरी कोड दर्ज करें। पुराने डिवाइस की कुंजी तुरंत बंद हो जाएगी।",
    startPlaceholder: "रिकवरी कोड पेस्ट करें",
    startSubmit: "खाता वापस लाएँ",
    startCancel: "रद्द करें",
    startInvalid: "सहेजा हुआ पूरा रिकवरी कोड दर्ज करें।",
    startFailed: "यह रिकवरी कोड काम नहीं आया या पहले इस्तेमाल हो चुका है।",
    recoveredTitle: "खाता आ गया — नया रिकवरी कोड सहेजें",
    recoveredHint: "पुराना रिकवरी कोड इस्तेमाल हो गया है और पुराने डिवाइस की कुंजी बंद है।",
    settingsTitle: "रिकवरी कोड",
    settingsHint:
      "खाता दूसरे फोन पर ले जाने के लिए नया एक-बार का कोड बनाएँ। नया कोड बनाने से पुराना बंद हो जाएगा।",
    settingsBtn: "नया रिकवरी कोड बनाएँ",
    settingsSaved: "सहेजा गया। यह कोड निजी रखें।",
  },
} as const;

export function rt(lang: Lang, key: keyof (typeof RECOVERY_COPY)["en-IN"]): string {
  return RECOVERY_COPY[lang === "hi-IN" ? "hi-IN" : "en-IN"][key];
}

export const NEED_FRESH_RECOVERY_KEY = "bachatbol.needFreshRecovery";
export const SHOW_INITIAL_RECOVERY_KEY = "bachatbol.showInitialRecovery";
