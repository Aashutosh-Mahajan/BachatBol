export type PaymentApp = {
  packageName: string;
  name: string;
  nameHi: string;
};

/** Same packages as NotificationParser.ALLOWLIST on android/listener 498523b. */
export const PAYMENT_APPS: PaymentApp[] = [
  { packageName: "com.google.android.apps.nbu.paisa.user", name: "Google Pay", nameHi: "Google Pay" },
  { packageName: "com.phonepe.app", name: "PhonePe", nameHi: "PhonePe" },
  { packageName: "net.one97.paytm", name: "Paytm", nameHi: "Paytm" },
  { packageName: "in.org.npci.upiapp", name: "BHIM", nameHi: "BHIM" },
  { packageName: "in.amazon.mShop.android.shopping", name: "Amazon", nameHi: "Amazon" },
  { packageName: "com.google.android.apps.messaging", name: "Google Messages", nameHi: "Google Messages" },
  { packageName: "com.samsung.android.messaging", name: "Samsung Messages", nameHi: "Samsung Messages" },
  { packageName: "com.android.mms", name: "Messages", nameHi: "Messages" },
  { packageName: "com.snapwork.hdfc", name: "HDFC Bank", nameHi: "HDFC Bank" },
  { packageName: "com.csam.icici.bank.imobile", name: "iMobile", nameHi: "iMobile" },
  { packageName: "com.sbi.lotusintouch", name: "YONO SBI", nameHi: "YONO SBI" },
  { packageName: "com.axis.mobile", name: "Axis Mobile", nameHi: "Axis Mobile" },
  { packageName: "com.msf.kbank.mobile", name: "Kotak", nameHi: "Kotak" },
];

export function appLabel(app: PaymentApp, lang: "en-IN" | "hi-IN"): string {
  return lang === "hi-IN" ? app.nameHi : app.name;
}

export function appsOffByDefault(enabledApps: string[] | null | undefined): boolean {
  return !enabledApps || enabledApps.length === 0;
}
