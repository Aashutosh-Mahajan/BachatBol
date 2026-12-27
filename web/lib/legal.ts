import type { Lang } from "./copy";
import drafted from "./i18n/signin.json" with { type: "json" };

// The privacy page describes own-voice reminders only in a build that has them.
const OWN_VOICE = process.env.NEXT_PUBLIC_OWN_VOICE === "1";
const CALL = process.env.NEXT_PUBLIC_CALL_COACH === "1";

/** Shown on the public privacy pages. scripts/legal.test.mjs checks it before a release. */
export const SUPPORT_EMAIL = "atharva.chauhan@ethiccode.in";

type Section = { title: string; body: string[] };
type Doc = { title: string; intro: string; sections: Section[] };
type Pair = { en: Doc; hi: Doc };

export const UPDATED = { en: "Last updated: 26 December 2026", hi: "आखिरी बदलाव: 26 दिसंबर 2026" };

export const PRIVACY: Pair = {
  en: {
    title: "Privacy policy",
    intro: "BachatBol is made by Developer’s Coffee. This page says what the app and website keep, where it goes and how to delete it.",
    sections: [
      {
        title: "What we keep",
        body: [
          "The numbers you enter: your balance, next income date and amount, daily needs, payments, bills and goals, and the names you give them.",
          "The answers we work out for you, a history of changes to your payments, the permissions you gave, and your language.",
          "We do not ask for your name, phone number, bank password or card number. A private account does not need an email address; only our five demo accounts use one to sign in. The app does not connect to your bank and never moves money.",
        ],
      },
      {
        title: "Your account key",
        body: [
          "A private account has no login. A secret key is saved on your phone or in your browser. Our server keeps only a one-way code made from it, so we cannot read the key or send it to you again.",
          "You can make a recovery code in Settings and keep it somewhere safe. It opens your account on a new phone if you lose the key. We keep only a one-way code made from it too.",
          "“Sign in with email” works only for five demo accounts that we made for testing. We keep the demo address with that account until the account is deleted, and only a scrambled copy of the password. Any other address is refused and not saved. Everyone who has the password can open these accounts, so do not put your own information in them.",
        ],
      },
      {
        title: "Your network address",
        body: [
          "To stop misuse, we count requests from each network by the hour, and spoken answers also by the day. We store a one-way code made from your network address with that count, not the address itself. This count is not linked to your account and is not removed when you delete it.",
          "The companies that host BachatBol may keep their own technical logs, which can include your network address.",
        ],
      },
      {
        title: "Sarvam AI: spoken answers, questions, recordings and receipts",
        body: [
          "If you ask to hear an answer, its text goes to Sarvam AI, an Indian company, which turns it into speech. The text contains amounts and dates. If you typed your own item name, we send “This item” instead of the name.",
          "If you type a question to BachatBol, the question may go to Sarvam exactly as you wrote it, with any names and amounts in it. A spoken answer about repeated spending can include shop names from your payments. Do not type passwords, OTPs or card numbers.",
          "In a private account, nothing goes to Sarvam until you allow it. You can turn it off in Settings. The demo does not ask before it speaks an answer about a purchase, because it uses sample data. It does ask before a typed question or an answer with shop names is sent.",
          "If you record your voice, or add a photo of a receipt or a bank statement, that recording or file goes to Sarvam to be read. We always ask first, in the demo too. A statement can show your name, your account number and all its payments. BachatBol does not keep the recording or the file. We keep the payments you see for checking, and a one-way code made from the file so that it is not added twice. Sarvam handles what it receives under its own privacy policy.",
          ...(CALL ? ["If you call the coach, your voice goes straight from your phone or computer to Sarvam while the call lasts. For your questions we give Sarvam finished sentences with amounts, dates and shop names from your account, and nothing else from it. Sarvam keeps a recording and the text of the call, and the BachatBol team can open them. Deleting your BachatBol account does not delete those. BachatBol keeps the sentences it gave for about a day, so that you can check them. We always ask first, in the demo too."] : []),
          ...(OWN_VOICE
            ? ["If you turn on reminders in your own voice, you record a short clip of yourself. The clip stays in your browser. Each time you ask for a reminder, the clip and the reminder’s words, with its amounts but without your goal’s name, go to Sarvam, which speaks them in your voice. BachatBol’s server passes the clip on and does not keep it, and we do not save a voice at Sarvam. We always ask first, in the demo too. You can delete the clip on the Goals page, and signing out deletes it as well."]
            : []),
          "The sound of a spoken reply is saved with your account, so that a repeated request does not have to be made again. Once it is 24 hours old, it is cleared automatically while BachatBol is in use, so it can stay somewhat longer. The text stays until you delete the account.",
        ],
      },
      {
        title: "Where your data is",
        body: [
          "Our database (Neon) and our server (Google Cloud) are in Singapore. The website is delivered by Vercel. We use these companies only to run BachatBol. Data travels over an encrypted connection.",
          "We do not sell your data. BachatBol has no ads and no advertising trackers.",
        ],
      },
      {
        title: "How long we keep it",
        body: [
          "We keep a private account until you delete it. A deleted account can stay in our database’s recovery history for a few hours before it is gone from there too.",
          "A demo closes after 24 hours. Its data is then deleted automatically while BachatBol is in use, so it can stay somewhat longer.",
        ],
      },
      {
        title: "What stays on your device",
        body: ["Your account key, your language and your choices are saved on your device so that the app can open your account. We do not use them to follow you on other websites."],
      },
    ],
  },
  hi: {
    title: "निजता नीति",
    intro: "BachatBol को Developer’s Coffee ने बनाया है। यहाँ लिखा है कि ऐप और वेबसाइट क्या सहेजते हैं, वह कहाँ जाता है और उसे कैसे हटाएँ।",
    sections: [
      {
        title: "हम क्या सहेजते हैं",
        body: [
          "आपकी लिखी जानकारी: बैलेंस, अगली आमदनी की तारीख और रकम, रोज़ की ज़रूरतें, भुगतान, बिल, लक्ष्य और उनके नाम।",
          "आपके लिए निकाले गए जवाब, भुगतानों में हुए बदलाव, आपकी दी हुई अनुमतियाँ और आपकी भाषा।",
          "हम आपका नाम, फ़ोन नंबर, बैंक का पासवर्ड या कार्ड नंबर नहीं माँगते। निजी खाते के लिए ईमेल नहीं चाहिए; सिर्फ़ हमारे पाँच डेमो खाते ईमेल से खुलते हैं। ऐप आपके बैंक से नहीं जुड़ता और कभी पैसे नहीं भेजता।",
        ],
      },
      {
        title: "आपके खाते की कुंजी",
        body: ["निजी खाते में लॉगिन नहीं होता। एक गुप्त कुंजी आपके फ़ोन या ब्राउज़र में रहती है। हमारे सर्वर पर उससे बना सिर्फ़ एक कोड रहता है, जिससे कुंजी वापस नहीं निकल सकती। इसलिए हम कुंजी न पढ़ सकते हैं, न दोबारा भेज सकते हैं।", "सेटिंग में रिकवरी कोड बनाकर उसे सुरक्षित जगह रखें। कुंजी खो जाए, तो उससे नए फ़ोन पर आपका खाता खुलता है। उससे बना भी सिर्फ़ एक कोड हमारे पास रहता है।", "“ईमेल से साइन इन करें” सिर्फ़ उन पाँच डेमो खातों के लिए है, जो हमने जाँच के लिए बनाए हैं। डेमो ईमेल उस खाते के साथ तब तक रहता है, जब तक खाता हटाया न जाए। पासवर्ड से बना सिर्फ़ एक कोड रहता है, पासवर्ड नहीं। कोई और ईमेल लिखने पर साइन इन नहीं होता और वह ईमेल सहेजा नहीं जाता। जिसके पास पासवर्ड है, वह ये खाते खोल सकता है, इसलिए इनमें अपनी जानकारी न लिखें।"],
      },
      {
        title: "आपका नेटवर्क पता",
        body: [
          "गलत इस्तेमाल रोकने के लिए हम हर नेटवर्क से आए अनुरोध घंटे के हिसाब से, और बोले गए जवाब दिन के हिसाब से भी गिनते हैं। गिनती के साथ पता नहीं, उससे बना एक कोड रखते हैं। यह गिनती आपके खाते से नहीं जुड़ी है और खाता हटाने पर नहीं हटती।",
          "जिन कंपनियों के सर्वर पर BachatBol चलता है, वे अपने तकनीकी रिकॉर्ड रख सकती हैं, जिनमें आपका नेटवर्क पता हो सकता है।",
        ],
      },
      {
        title: "Sarvam AI: बोले गए जवाब, सवाल, रिकॉर्डिंग और रसीदें",
        body: [
          "जब आप जवाब सुनना चाहते हैं, तो उसका टेक्स्ट भारतीय कंपनी Sarvam AI को जाता है, जो उसे आवाज़ में बदलती है। उसमें रकम और तारीखें होती हैं। चीज़ का नाम आपने खुद लिखा हो, तो नाम की जगह “इस चीज़” भेजा जाता है।",
          "BachatBol से लिखकर सवाल पूछने पर आपका सवाल, उसमें लिखे नाम और रकम के साथ, ज्यों का त्यों Sarvam को जा सकता है। बार-बार होने वाले खर्च के बारे में बोले गए जवाब में आपके भुगतानों से दुकानों के नाम हो सकते हैं। पासवर्ड, OTP या कार्ड नंबर न लिखें।",
          "निजी खाते से आपकी अनुमति के बिना Sarvam को कुछ नहीं जाता। इसे सेटिंग में बंद कर सकते हैं। डेमो में नमूना डेटा है, इसलिए खरीदारी का जवाब सुनाने से पहले नहीं पूछा जाता। लिखा हुआ सवाल या दुकानों के नाम वाला जवाब भेजने से पहले डेमो में भी पूछा जाता है।",
          "अगर आप आवाज़ रिकॉर्ड करते हैं, या रसीद की फ़ोटो या बैंक स्टेटमेंट जोड़ते हैं, तो वह रिकॉर्डिंग या फ़ाइल पढ़ने के लिए Sarvam को जाती है। हम पहले अनुमति लेते हैं, डेमो में भी। स्टेटमेंट में आपका नाम, खाता नंबर और सारे भुगतान दिख सकते हैं। BachatBol रिकॉर्डिंग या फ़ाइल नहीं रखता। हम वे भुगतान रखते हैं जो आपको जाँचने के लिए दिखते हैं, और फ़ाइल से बना एक कोड, ताकि वही फ़ाइल दोबारा न जुड़े। Sarvam को मिली जानकारी पर उसकी अपनी निजता नीति लागू होती है।",
          ...(CALL ? ["जब आप कोच को कॉल करते हैं, तो कॉल के दौरान आपकी आवाज़ आपके फ़ोन या कंप्यूटर से सीधे Sarvam को जाती है। आपके सवालों के लिए हम Sarvam को आपके खाते की रकम, तारीख़ और दुकानों के नाम वाले तैयार वाक्य देते हैं, खाते का और कुछ नहीं। Sarvam कॉल की रिकॉर्डिंग और लिखित रूप रखता है, और BachatBol की टीम उन्हें खोल सकती है। BachatBol खाता हटाने से वे नहीं हटते। BachatBol अपने दिए वाक्य लगभग एक दिन रखता है, ताकि आप उन्हें जाँच सकें। हम हमेशा पहले पूछते हैं, डेमो में भी।"] : []),
          ...(OWN_VOICE
            ? ["अगर आप अपनी आवाज़ में याद सुनना चालू करते हैं, तो आप अपनी एक छोटी क्लिप रिकॉर्ड करते हैं। क्लिप आपके ब्राउज़र में रहती है। हर बार याद माँगने पर वह क्लिप और याद के शब्द, रकम के साथ पर आपके लक्ष्य के नाम के बिना, Sarvam को जाते हैं, जो उन्हें आपकी आवाज़ में बोलता है। BachatBol का सर्वर क्लिप आगे भेजता है और उसे नहीं रखता, और हम Sarvam पर कोई आवाज़ सहेजते नहीं हैं। हम पहले अनुमति लेते हैं, डेमो में भी। आप क्लिप को लक्ष्य वाले पेज पर हटा सकते हैं, और साइन आउट करने पर भी वह हट जाती है।"]
            : []),
          "बोले गए जवाब की आवाज़ आपके खाते के साथ सहेजी जाती है, ताकि वही अनुरोध दोबारा न भेजना पड़े। 24 घंटे पुरानी होने पर वह अपने आप हटती है, पर यह काम तभी होता है जब BachatBol इस्तेमाल में हो। इसलिए वह कुछ और देर रह सकती है। टेक्स्ट खाता हटाने तक रहता है।",
        ],
      },
      {
        title: "आपका डेटा कहाँ है",
        body: [
          "हमारा डेटाबेस (Neon) और सर्वर (Google Cloud) सिंगापुर में हैं। वेबसाइट Vercel से खुलती है। इन कंपनियों का इस्तेमाल सिर्फ़ BachatBol चलाने के लिए होता है। डेटा एन्क्रिप्टेड कनेक्शन से जाता है।",
          "हम आपका डेटा नहीं बेचते। BachatBol में विज्ञापन या विज्ञापन वाले ट्रैकर नहीं हैं।",
        ],
      },
      {
        title: "डेटा कब तक रहता है",
        body: [
          "निजी खाता तब तक रहता है, जब तक आप उसे न हटाएँ। हटाया गया खाता डेटाबेस के रिकवरी रिकॉर्ड में कुछ घंटे रह सकता है, फिर वहाँ से भी हट जाता है।",
          "डेमो 24 घंटे बाद बंद हो जाता है। फिर उसका डेटा अपने आप हटता है, पर तभी जब BachatBol इस्तेमाल में हो। इसलिए वह कुछ और देर रह सकता है।",
        ],
      },
      {
        title: "आपके डिवाइस पर क्या रहता है",
        body: ["खाते की कुंजी, भाषा और आपकी पसंद आपके डिवाइस पर रहती हैं, ताकि ऐप आपका खाता खोल सके। इनसे दूसरी वेबसाइटों पर आपका पीछा नहीं किया जाता।"],
      },
    ],
  },
};

export const DELETE_ACCOUNT: Pair = {
  en: {
    title: "Delete your BachatBol account",
    intro: "BachatBol is made by Developer’s Coffee. You can delete your account and its data yourself, at any time.",
    sections: [
      {
        title: "How to delete it",
        body: ["1. Open BachatBol on the phone or browser where you use your account.", "2. Open Settings and find “Delete this account”.", "3. Tick the box, then press “Delete account”."],
      },
      {
        title: "What is deleted",
        body: ["Your balance, income, payments, bills, goals, answers, saved spoken replies and permissions are deleted at once. This cannot be undone. A copy can stay in our database’s recovery history for a few hours."],
      },
      {
        title: "What is not deleted",
        body: ["Counts of requests per network stay for a while. They are not linked to your account. If text from your account went to Sarvam, Sarvam handles it under its own privacy policy."],
      },
      {
        title: "If you only remove the app",
        body: ["Removing the app or clearing browser data deletes the key on your device, but not the account on our server. Delete the account in Settings first."],
      },
      {
        title: "If you lost your phone or key",
        body: ["If you saved a recovery code, use it to open your account on another phone or browser, then delete it in Settings.", "A private account is not linked to your name, phone number or email address, so we cannot tell which account is yours. Without the key or the recovery code, neither you nor we can open or delete that one account."],
      },
    ],
  },
  hi: {
    title: "अपना BachatBol खाता हटाएँ",
    intro: "BachatBol को Developer’s Coffee ने बनाया है। आप अपना खाता और उसका डेटा कभी भी खुद हटा सकते हैं।",
    sections: [
      {
        title: "कैसे हटाएँ",
        body: ["1. जिस फ़ोन या ब्राउज़र में आपका खाता है, उसमें BachatBol खोलें।", "2. सेटिंग में “यह खाता हटाएँ” पर जाएँ।", "3. बॉक्स पर निशान लगाएँ और “खाता हटाएँ” दबाएँ।"],
      },
      {
        title: "क्या हट जाता है",
        body: ["बैलेंस, आमदनी, भुगतान, बिल, लक्ष्य, जवाब, सहेजी गई आवाज़ और अनुमतियाँ तुरंत हट जाती हैं। इन्हें वापस नहीं लाया जा सकता। डेटाबेस के रिकवरी रिकॉर्ड में एक कॉपी कुछ घंटे रह सकती है।"],
      },
      {
        title: "क्या नहीं हटता",
        body: ["हर नेटवर्क से आए अनुरोधों की गिनती कुछ समय रहती है। वह आपके खाते से नहीं जुड़ी है। अगर आपके खाते से कोई टेक्स्ट Sarvam को गया था, तो वह उसकी अपनी निजता नीति के हिसाब से रहता है।"],
      },
      {
        title: "अगर सिर्फ़ ऐप हटाया",
        body: ["ऐप हटाने या ब्राउज़र का डेटा मिटाने से आपके डिवाइस की कुंजी हटती है, सर्वर पर रखा खाता नहीं। पहले सेटिंग में खाता हटाएँ।"],
      },
      {
        title: "अगर फ़ोन या कुंजी खो गई",
        body: ["रिकवरी कोड सहेजा हो, तो उससे दूसरे फ़ोन या ब्राउज़र पर खाता खोलें और सेटिंग में उसे हटा दें।", "निजी खाता आपके नाम, फ़ोन नंबर या ईमेल से नहीं जुड़ा है, इसलिए हम नहीं पहचान सकते कि कौन सा खाता आपका है। कुंजी या रिकवरी कोड के बिना उस खाते को न आप खोल या हटा सकते हैं, न हम।"],
      },
    ],
  },
};

export const LEGAL_TEXT = {
  en: { privacy: "Privacy", remove: "Delete account", help: "Help", mail: "Write to us:", noMail: "Our support email will be added here before launch.", sarvam: "Sarvam’s privacy policy", warn: "Never send your account key, bank password or OTP." },
  hi: { privacy: "निजता", remove: "खाता हटाएँ", help: "मदद", mail: "हमें लिखें:", noMail: "लॉन्च से पहले यहाँ सपोर्ट ईमेल जोड़ा जाएगा।", sarvam: "Sarvam की निजता नीति", warn: "खाते की कुंजी, बैंक का पासवर्ड या OTP कभी न भेजें।" },
};

export const legalLang = (lang: Lang): "en" | "hi" => (lang === "hi-IN" ? "hi" : "en");

/** The link names are in every language. The pages behind them are only in English and Hindi. */
export function legalLinks(lang: Lang): { privacy: string; remove: string } {
  const own = lang === "en-IN" || lang === "hi-IN" ? null : drafted[lang];
  return own ? { privacy: own.link_privacy, remove: own.link_remove } : LEGAL_TEXT[legalLang(lang)];
}
