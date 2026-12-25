/** Pure helpers for the demo's sample alerts. Mirrors evals/e2e/run_e2e.py. */
import type { CaptureNotification, CaptureResult } from "./contracts";
import type { Lang } from "./copy";

export type SampleUpload = Pick<
  CaptureNotification,
  "source_app" | "source_kind" | "txn_type" | "direction" | "amount_paise" | "merchant_raw" | "ref_id" | "fingerprint"
> & { same_time_as?: string };

export type Sample = {
  id: string;
  raw_text: string;
  uploads: SampleUpload[];
  blocked_on_phone?: string;
};

export type Outcome = CaptureResult["outcome"] | "blocked";

/** The earlier sample that must be sent first, because this one repeats its alert. */
export function needs(sample: Sample): string | null {
  return sample.uploads.find((upload) => upload.same_time_as)?.same_time_as ?? null;
}

export function toNotification(
  { same_time_as: _, ...parsed }: SampleUpload,
  eventTime: string,
  postedAt: string,
  deviceId: string,
): CaptureNotification {
  return {
    ...parsed,
    device_id: deviceId,
    sender: null,
    status: "success",
    currency: "INR",
    original_amount_minor: null,
    original_currency: null,
    account_last4: "0001",
    balance_paise: null,
    balance_as_of: null,
    event_time: eventTime,
    posted_at: postedAt,
    parser_version: "1",
    confidence: 0.97,
  };
}

type Copy = Record<string, string>;

const en: Copy = {
  title: "Sample alerts",
  intro: "Made-up alerts, like the ones your phone gets. Tap one and watch the numbers above.",
  send: "Send",
  sending: "Sending…",
  retry: "Try again",
  first: "Send the UPI payment first.",
  failed: "This sample did not go through.",
  payment: "A UPI payment",
  repost: "The same alert again",
  bank_copy: "The bank's alert for that payment",
  identical_pair: "Two real payments, same amount",
  refund: "A refund for an older order",
  otp: "An OTP message",
  scam: "A fake \"money credited\" message",
  created: "Saved as one payment.",
  created_pair: "Saved as two separate payments.",
  created_refund: "Refund added to your balance.",
  ignored: "Ignored. It is the same alert again.",
  merged: "Matched to the payment you already have. Still one payment.",
  updated: "Updated the payment you already have.",
  review: "Not sure about this one. Please check it in Review.",
  other: "Received, but not saved as a payment.",
  blocked: "Blocked on phone (recorded result). Nothing was sent.",
};

const hi: Copy = {
  title: "नमूना अलर्ट",
  intro: "ये बनाए हुए अलर्ट हैं, जैसे आपके फ़ोन पर आते हैं। एक दबाएँ और ऊपर की रकम देखें।",
  send: "भेजें",
  sending: "भेज रहे हैं…",
  retry: "फिर कोशिश करें",
  first: "पहले UPI भुगतान भेजें।",
  failed: "यह नमूना नहीं भेजा जा सका।",
  payment: "एक UPI भुगतान",
  repost: "वही अलर्ट दोबारा",
  bank_copy: "उसी भुगतान का बैंक अलर्ट",
  identical_pair: "एक ही रकम के दो असली भुगतान",
  refund: "पुराने ऑर्डर का रिफ़ंड",
  otp: "OTP वाला मैसेज",
  scam: "पैसे आने का नकली मैसेज",
  created: "एक भुगतान के रूप में सहेजा गया।",
  created_pair: "दो अलग भुगतान के रूप में सहेजे गए।",
  created_refund: "रिफ़ंड आपके बैलेंस में जुड़ गया।",
  ignored: "छोड़ दिया गया। यह वही अलर्ट है।",
  merged: "पहले से सहेजे भुगतान से मिल गया। भुगतान एक ही है।",
  updated: "पहले से सहेजा भुगतान अपडेट हुआ।",
  review: "इस पर भरोसा नहीं है। इसे जाँच में देखें।",
  other: "अलर्ट मिला, पर भुगतान के रूप में नहीं सहेजा गया।",
  blocked: "फ़ोन पर ही रोका गया (रिकॉर्ड किया नतीजा)। कुछ नहीं भेजा गया।",
};

export const sampleCopy: Record<Lang, Copy> = { "en-IN": en, "hi-IN": hi };

/** Which line to show. It always follows what the server answered. */
export function resultKey(sample: Sample, outcomes: Outcome[]): string {
  const odd = outcomes.find((outcome) => outcome !== outcomes[0]);
  const outcome = odd ? (outcomes.includes("review") ? "review" : "other") : outcomes[0];
  if (outcome === "created") {
    if (outcomes.length > 1) return "created_pair";
    return sample.uploads[0].txn_type === "refund" ? "created_refund" : "created";
  }
  return ["ignored", "merged", "updated", "review", "blocked"].includes(outcome) ? outcome : "other";
}
