# Features and their state

Checked against the code and <https://bachatbol.vercel.app> on 26 December 2026.

**Live** means anyone can use it at that address. **Switched off** means the screen and the server code exist, but
the live site does not offer it.

## Live

| Feature | What it does |
|---|---|
| Safe to spend today | One amount for today, after bills, goals, a buffer and daily essentials, spread until payday |
| Buy or Wait | Type an item and a price. The answer is BUY, WAIT until a date, or SKIP, with the sums. If income or balance is missing, it asks |
| Spoken answers | Reads the answer aloud in English or Hindi (Sarvam Bulbul), up to a daily limit |
| Forecast | The next 30 days, with and without a purchase |
| Spending | This month by category, against the same days last month |
| Leaks | Repeated small payments, subscriptions and fees, with what they cost in a year |
| Goals and bills | Add, change, delete, and mark as paid |
| Add spend | Type a payment |
| Spoken entry | Say a payment, check the draft, save it (Saaras), up to a daily limit. Tested with 14 short computer-voice clips: every amount was right, one Hindi shop name was not |
| Spoken setup | Say income, bills and goals to fill in the setup form (Dictate). Tested with three computer-voice clips, all right |
| Receipts and statements | Turn a photo or PDF into drafts for Review (Document AI), up to a daily limit. Statements can have one or two columns. Rows that are not clear are left out. Every amount returned in real tests on invented files was right |
| Offline page | Without internet, the app says so instead of showing a browser error. It stores no account data |
| Review and undo | Decide on unclear payments, undo one, or split two that were joined |
| Sample alerts | In the demo, send invented payment alerts and see each payment counted once |
| Languages | English and Hindi, plus nine in Beta: Bengali, Tamil, Telugu, Kannada, Malayalam, Marathi, Gujarati, Punjabi, Odia. No fluent reader has checked the Beta ones |
| Private account | No email needed. A recovery code opens it on another device |
| Email sign-in | Only for fixed demo accounts with sample data. There is no sign-up |
| Privacy | Privacy page, and deleting the account with its data |

## Switched off

| Feature | What it does | Tested with |
|---|---|---|
| Coach | Answer a typed question using read-only figures, with optional advice (Prism, 105B, Token Factory) | One question for each model, all correct. The whole coach then got an empty reply from Sarvam 105B twice, so it stays off |

## Android

The app in `android/` opens the web app. The code that reads payment alerts has unit tests, but the current build does
not include the alert listener. An earlier signed build was
opened on one Samsung phone with sample data. It is not on Google Play.

## In the code, not live yet

Tested with real Sarvam calls on invented data, except the Android build: a weekly recap to read or hear, data export, editing and deleting payments,
remembered shops, suggested categories (Prism and EmbeddingGemma 2), UPI screenshots, spoken questions for the coach,
speech in all eleven languages, goal reminders in your own voice, and an Android build with payment alerts.

## Not built

The voice call with the coach is off. In real calls with computer-spoken questions, the agent understood English and all ten Indian languages, gave the sample figure correctly each time and refused to send money. The button on the screen worked in a browser. Real figures by voice are not tested: the agent's tools can only reach this code after it is online ([docs/voice-agent.md](voice-agent.md)).
