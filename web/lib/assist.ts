import type { Lang } from "./copy";

/** Words for the receipt and coach panels. Languages other than Hindi show English until a fluent person has written them. */
const en = {
  scanTitle: "Add a receipt or statement",
  scanHint: "Choose a photo of a receipt, or a bank statement PDF without a password. You check every payment before it is saved.",
  scanConsentImage: "Allow sending this photo to Sarvam so it can read the shop, date and amount. BachatBol does not keep the photo.",
  scanConsentStatement: "Allow sending this statement to Sarvam so it can read the payments. BachatBol does not keep the file.",
  scanAllow: "Allow and read it",
  scanCancel: "Cancel",
  scanPick: "Choose a file",
  scanReading: "Reading it. This can take up to a minute…",
  scanFound: "Payments to check: {n}",
  scanReview: "Check them in Review",
  scanNothing: "No payment was found in that file. Add it by hand instead.",
  scanRepeat: "This file was read before, so nothing was added again. Any payments found then are in Review or Spending.",
  scanUnreadable: "That file could not be read. Try a clearer photo, or add the payment by hand.",
  scanType: "Choose a JPG or PNG photo, or a PDF.",
  scanTooLarge: "That file is over 10 MB. Choose a smaller one.",
  scanLocked: "That PDF could not be used. It may have a password or too many pages.",
  scanDayLimit: "Reading files has reached its limit for today. Add the payment by hand.",
  scanTooMany: "Too many files for now. Wait an hour, or add the payment by hand.",
  scanUnavailable: "Reading files is not available right now. Add the payment by hand.",
  scanOffline: "You are offline. Try again when you are back.",
  coachTitle: "Ask about your money",
  coachHint: "For example: “Can I buy a phone for ₹18,000?” or “Where does my money leak?”",
  coachLabel: "Your question",
  coachWarn: "Do not type passwords, OTPs or card numbers.",
  coachAsk: "Ask",
  coachWorking: "Working it out…",
  coachSteps: "How it got there",
  coachNote: "Written by Sarvam, without numbers. Every amount above is calculated by BachatBol.",
  coachConsent: "This answer is from BachatBol’s own sums. Allow sending your question to Sarvam for a fuller reply.",
  coachAllow: "Allow and ask again",
  coachReduced: "Sarvam did not take part this time. The amounts are still right.",
  coachFailed: "No answer came back. Try again.",
  coachEmpty: "Type a question first.",
};

const hi: Record<keyof typeof en, string> = {
  scanTitle: "रसीद या स्टेटमेंट जोड़ें",
  scanHint: "रसीद की फ़ोटो या बिना पासवर्ड वाला बैंक स्टेटमेंट PDF चुनें। सहेजने से पहले हर भुगतान आप जाँचेंगे।",
  scanConsentImage: "यह फ़ोटो Sarvam को भेजने की अनुमति दें, ताकि दुकान, तारीख और रकम पढ़ी जा सके। BachatBol फ़ोटो नहीं रखता।",
  scanConsentStatement: "यह स्टेटमेंट Sarvam को भेजने की अनुमति दें, ताकि भुगतान पढ़े जा सकें। BachatBol फ़ाइल नहीं रखता।",
  scanAllow: "अनुमति दें और पढ़ें",
  scanCancel: "रद्द करें",
  scanPick: "फ़ाइल चुनें",
  scanReading: "पढ़ा जा रहा है। इसमें एक मिनट तक लग सकता है…",
  scanFound: "जाँचने के लिए भुगतान: {n}",
  scanReview: "जाँच में देखें",
  scanNothing: "उस फ़ाइल में कोई भुगतान नहीं मिला। उसे खुद लिखकर जोड़ें।",
  scanRepeat: "यह फ़ाइल पहले पढ़ी जा चुकी है, इसलिए दोबारा कुछ नहीं जोड़ा गया। तब मिले भुगतान जाँच या खर्च में हैं।",
  scanUnreadable: "वह फ़ाइल पढ़ी नहीं जा सकी। साफ़ फ़ोटो लें या भुगतान खुद लिखें।",
  scanType: "JPG या PNG फ़ोटो, या PDF चुनें।",
  scanTooLarge: "वह फ़ाइल 10 MB से बड़ी है। छोटी फ़ाइल चुनें।",
  scanLocked: "वह PDF काम नहीं आ सका। उसमें पासवर्ड या बहुत ज़्यादा पन्ने हो सकते हैं।",
  scanDayLimit: "आज फ़ाइलें पढ़ने की सीमा पूरी हो गई है। भुगतान खुद लिखें।",
  scanTooMany: "अभी बहुत फ़ाइलें हो गईं। एक घंटा रुकें या भुगतान खुद लिखें।",
  scanUnavailable: "फ़ाइल पढ़ना अभी उपलब्ध नहीं है। भुगतान खुद लिखें।",
  scanOffline: "आप ऑफ़लाइन हैं। वापस आने पर फिर कोशिश करें।",
  coachTitle: "अपने पैसों के बारे में पूछें",
  coachHint: "जैसे: “क्या मैं ₹18,000 का फ़ोन ले सकता हूँ?” या “मेरा पैसा कहाँ रिस रहा है?”",
  coachLabel: "आपका सवाल",
  coachWarn: "पासवर्ड, OTP या कार्ड नंबर न लिखें।",
  coachAsk: "पूछें",
  coachWorking: "हिसाब लगाया जा रहा है…",
  coachSteps: "जवाब कैसे बना",
  coachNote: "यह बात Sarvam ने बिना रकम के लिखी है। ऊपर की हर रकम BachatBol ने जोड़ी है।",
  coachConsent: "यह जवाब BachatBol के अपने हिसाब से है। पूरा जवाब पाने के लिए सवाल Sarvam को भेजने की अनुमति दें।",
  coachAllow: "अनुमति दें और फिर पूछें",
  coachReduced: "इस बार Sarvam शामिल नहीं हुआ। रकम फिर भी सही है।",
  coachFailed: "जवाब नहीं आया। फिर कोशिश करें।",
  coachEmpty: "पहले सवाल लिखें।",
};

export type AssistKey = keyof typeof en;

export function assist(lang: Lang, key: AssistKey, vars: Record<string, string | number> = {}): string {
  return (lang === "hi-IN" ? hi : en)[key].replace(/\{(\w+)\}/g, (_, name: string) => String(vars[name] ?? ""));
}

export const ASSIST_KEYS = Object.keys(en) as AssistKey[];
