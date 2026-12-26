# Features and their state

Checked against the code and <https://bachatbol.vercel.app> on 26 December 2026.

**Live** means anyone can use it at that address. **Switched off** means the screen and the server code exist, but
the live site does not offer it. **No screen yet** means only the server part exists.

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
| Review and undo | Decide on unclear payments, undo one, or split two that were joined |
| Sample alerts | In the demo, send invented payment alerts and see each payment counted once |
| Languages | English and Hindi, plus nine in Beta: Bengali, Tamil, Telugu, Kannada, Malayalam, Marathi, Gujarati, Punjabi, Odia. No fluent reader has checked the Beta ones |
| Private account | No email needed. A recovery code opens it on another device |
| Email sign-in | Only for fixed demo accounts with sample data. There is no sign-up |
| Privacy | Privacy page, and deleting the account with its data |

## Switched off

| Feature | What it does | Tested with |
|---|---|---|
| Spoken entry | Say a payment, check the draft, save it (Saaras) | 12 short computer-voice clips, all right |
| Spoken setup | Say income, bills and goals to fill in the setup form (Dictate) | One English and one Hindi clip, both right |

## No screen yet

| Feature | What the server can do | Tested with |
|---|---|---|
| Receipts and statements | Turn a photo or PDF into drafts for Review (Document AI) | 10 invented images and 3 statements. Every amount returned was right. A two-column statement gave no rows |
| Coach | Answer a typed question using read-only figures, with optional advice (Prism, 105B, Token Factory) | One question for each model, all correct |

## Android

The app in `android/` opens the web app. The code that reads payment alerts has unit tests, but the current build does
not include the alert listener. It has not been tried on a phone and is not on Google Play.

## Not built

Weekly spoken recap, a phone or voice-call coach, and nudges in the user's own voice.
