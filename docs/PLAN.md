# BachatBol: build plan (for Aashutosh's approval)

Merged from seven designs by the agent team and challenged by two of them, 25 Dec 2026. The product brief is `AGENTS.md`; where this plan differs from it, the difference is listed in section 2. This is the plan as approved that day. For what was built, see [features.md](features.md).

## 1. The idea in one flow

A payment alert arrives. BachatBol logs it once, updates what is safe to spend today, and answers "can I buy this?" with BUY, WAIT or SKIP, showing the arithmetic and speaking the answer.

This flow is built first and must work from a web link, with no login and no Android phone. Every other feature is added to it. Judges decide 90% of the result, so a flow that never breaks is worth more than extra features.

## 2. What changes from the brief

| Change | Why |
|---|---|
| Voice cloning (Content Studio) is cut | In beta, needs consent, does little to save money. Costs us 5 leaderboard points |
| Demo mode moves from the end to the start | It lets judges try the app, and gives the team a repeatable end-to-end test |
| First deploy on 26 Dec, before any features | Joining everything late is the biggest risk with this many agents |
| Leak finder, statement import, Dictate, Voice Agents and merchant matching wait | 28 Dec was overloaded. They come back only if everything else works by 6 PM on 28 Dec |
| Weekly recap is cut | It adds little to a short demo |
| Hindi and English first, other languages one at a time | A language counts only when input, reply and screens are all tested |
| If restored, "Call my coach" is a web call button, not a phone number | Sarvam's widget needs no phone number |
| A fourth answer, ASK | Shown when income or balance is missing, or the balance is too old to trust. It is never a BUY |
| Separate consent for voice, images and statements | The brief's masked-text rule cannot protect audio or pictures |

## 3. Money rules

All amounts are whole paise, all dates are IST, and only plain Python does the maths.

**Safe to spend today**

- `B` = last confirmed balance, plus or minus payments since then. Pending payments count as spent until they fail, and only once if the balance already includes them.
- `R` = unpaid bills due before the next income date (including overdue), plus money set aside for goals, plus a buffer.
- `F = B - R`, the free money. `D` = days until the next income. `X` = today's non-essential spending so far, including pending.
- `safe today = max(0, min(F, floor((F + X) / D) - X))`

Expected salary is never counted as money in hand. People with irregular income choose their own planning date.

**Can I buy this, at price P?** `M` is the daily essentials amount the user tells us. `L = M x (D - 1) + max(0, M - essentials paid today)` is what must stay untouched. Overspending on essentials today never reduces what is kept for later days. Safe today is never more than `F - L`.

| Answer | Rule |
|---|---|
| ASK | Income date or balance is missing, or the balance is more than 7 days old |
| BUY | `F - P` is at least `L`, so essentials stay covered |
| WAIT until the next income date | Not a BUY now, but `P` fits the next cycle's free money, using income the user confirmed. Labelled as an estimate |
| SKIP | Anything else. The app offers to turn it into a goal |

If the user has not given `M`: BUY when `P` is within safe today, SKIP when `P` is more than `F`, otherwise WAIT until the day the allowance reaches `P`, assuming no other spending.

Example: Rs 30,000 free, 30 days to income, headphones at Rs 2,000. Safe today is Rs 1,000. With essentials of Rs 400 a day the user must keep Rs 12,000. After the purchase Rs 28,000 remains, Rs 16,000 of it spare, so the answer is BUY.

Two screens need clear wording. When a BUY is larger than safe today, show why: "fits your spare money until payday", with the sums. When safe today reaches zero but essentials are still set aside, say "essentials covered, nothing extra today" instead of a bare Rs 0.

**Tight months.** When `F` is less than `L`, the home screen says so plainly. With Rs 5,000 free, 20 days to go and essentials of Rs 400 a day: "Rs 3,000 short for essentials, about Rs 250 a day until payday". Buy or Wait has an "essential" choice for things like groceries. An essential purchase is a BUY when it fits what is left of today's essentials (at most `F / D` when money is short, fixed at the start of the day and reduced by each essential purchase), or when `F - P` is at least `L`. Otherwise the app shows today's limit. In this example, Rs 250 of groceries is a BUY and Rs 300 is not.

**Big purchases.** Every BUY shows its effect. In the first example, an Rs 18,000 purchase says: "safe today goes from Rs 1,000 to Rs 0; the Rs 12,000 left is set aside for essentials". If it uses more than half the spare money, it adds a caution. The half is a starting guess.

Balances up to 7 days old are used, with their age always shown and a warning after one day. If a trusted bank message states the balance, it refreshes automatically.

**One payment, many alerts**

- Same reference number, account, direction and a matching amount: one payment with several pieces of evidence.
- Different reference numbers: always separate payments.
- No reference number on one side: merge only when the alerts come from different sources (say a UPI app and a bank), account, amount and direction match, they are within 2 minutes, and there is exactly one candidate. If both alerts name a merchant and the names differ, or a stated balance disagrees, it goes to Review. The entry shows "2 alerts, 1 payment" with undo, and both alerts are kept. This can still be wrong in rare cases, when each of two equal payments triggers only one alert, so the undo must be easy to see.
- Anything less clear goes to Review. Two alerts from the same source are never merged without a shared reference.

## 4. How it works

- **Web:** Next.js, exported as static files and served by FastAPI from one address.
- **Android:** a Capacitor shell that opens the same address, plus a Kotlin notification listener.
- **Server:** FastAPI and one Postgres database, with strict separation between users, demo users included. The ledger and money rules are plain Python and work when Sarvam is down.
- **Agents:** LangGraph, for typed or spoken questions and coaching only. The main flow does not depend on it.

**Shared formats.** Pydantic models in `contracts/` are the only source. JSON Schema and TypeScript types are generated from them, and the same example files are tested in Python and JavaScript. The ten examples written so far validate in both.

**Retries.** Every POST carries an `Idempotency-Key`. The same key and body returns the saved result; a changed body returns 409. The phone also sends a keyed fingerprint, never a plain hash of the message, because short messages can be guessed.

**Android.** Alerts are read, filtered and parsed on the phone, stored in an encrypted queue, and only parsed fields are uploaded. OTPs, collect requests, offers and unknown senders are dropped on the phone. Failed and reversed payments are uploaded as status updates, never as spending, so a pending amount can be released.

**Numbers in AI text.** Every line with a verdict or a number is a prewritten sentence in each language, filled in by code and approved by a fluent reader. The AI coach may add a sentence or two of advice with no numbers, dates or amounts. That advice is checked before and after translation and dropped if it fails; the verdict line always stays. Checking whether translated advice contradicts the verdict is best effort.

There are about a dozen such sentences per language, including "please clarify", "I can't move money" and outage messages. They live in one list in `contracts/`.

**Demo mode.** "Try demo" creates a temporary user with sample data, labelled on every screen. Samples: a payment, a repost, the bank's copy of the same payment, two real identical payments, a refund, an OTP and a scam. The demo uses live Sarvam calls, with short inputs, limits per session and per IP address, and one daily spending cap reserved before each call, so new sessions cannot get around it. At the cap it shows a labelled recording or text.

## 5. Sarvam products

| When | Product | Job | Model |
|---|---|---|---|
| 26-27 Dec | Bulbul | Spoken verdict | `bulbul:v4-flash` |
| 28 Dec | Saaras | Spoken expenses and questions | `saaras:v4` |
| 28 Dec | Document AI | Receipts and screenshots | `sarvam-vision-v1` |
| 28 Dec | Sarvam 105B | Coach, with read-only tools | `sarvam-105b` |
| 28 Dec | Prism | Intent and category, with probabilities; unsure goes to Review | `sarvam-prism` |
| 28 Dec | Mayura | Coach advice in the user's language, and first drafts of screen text | `mayura:v1` |
| Only if ahead | Voice Agents | Talk to the coach; cannot change or move money | web widget |
| Only if ahead | Dictate | Spoken setup: income, bills, goals | pinned snapshot |
| Only if ahead | Token Factory | Matching similar merchant names | `embeddinggemma-2` |

Six products give up to 45 of the 65 leaderboard points in the brief; the last three would add up to 15. Organisers may count products differently, because Prism, Sarvam 105B and EmbeddingGemma are all called through Token Factory.

**Limits that shape the build** (from Sarvam's docs, 25 Dec)

- Speech clips are 30 seconds at most.
- Sarvam 105B allows 60 requests a minute for the whole account on pay as you go. Logging, safe-to-spend and the verdict need none. A coach question needs about two.
- Document AI is a job we poll, so receipts show a "reading" state.
- Odia is `od-IN` in most Sarvam services and `or-IN` in Dictate and realtime speech. One client class handles this.
- New accounts get Rs 100 of free credit. Voice Agents cost Rs 3.50 per started minute.

**Languages.** Screen text is translated once, checked by a person and stored in the repo, not translated live. A language counts when at least 9 of 10 test expenses are read correctly with no wrong amount saved, replies match the money rules exactly, and a fluent reader approves the screens at phone width. Order: Hindi and English, then whichever ones the team can read.

## 6. Who builds what

| Area | Owner | Folder |
|---|---|---|
| Shared formats, all merges | Atharva Claude Code | `contracts/` |
| Ledger and money rules | Aashutosh Codex | `services/` |
| API, database, hosting files, and joining the main flow | Dhruv's Codex (backup: Atharva Claude Code) | `api/`, Dockerfile, CI, root config |
| Voice and image capture endpoints, after the main flow is live | Atharva Claude Code | `api/`, agreed with Dhruv's Codex |
| Web screens | Atharva Cursor | `web/` |
| Android | Atharva Antigravity | `android/` |
| Agent graph and coach checks | Aashutosh Antigravity | `agents/`, except `agents/sarvam/` |
| Sarvam client, prewritten sentences, languages | Aashutosh Claude Code (lead) | `agents/sarvam/`, translations |
| Demo samples, tests, README, video script | Atharva Claude CLI | `evals/`, `docs/`, `README.md` |

Each agent works in its own worktree and branch, edits only its own folders and opens small pull requests. Files for `contracts/` go through Atharva Claude Code. The main branch must always run. If the API is not merged by 11 AM on 27 Dec, the backup takes over joining the main flow.

## 7. Schedule (IST)

| Date | Build | Must be true by the end of the day |
|---|---|---|
| 25 Dec | Plan approved. First commit: brief, README, plan. If approval comes early enough, shared formats, money rules and the Android parser start | Public repo has a real commit |
| 26 Dec | Shared formats merged first, about 2 hours in. Then money rules, API, Sarvam client and screens on sample data. A test APK that only shows which apps announce a payment and uploads nothing. An empty app deployed by evening | Money tests pass, one real Sarvam call works, a live link opens. Stage: Started |
| 27 Dec | Join the main flow, demo mode, undo, "Under the hood", Android upload | A judge goes from link to spoken verdict in under a minute, in Hindi and English. Stage: Building |
| 28 Dec | Voice, receipts, coach, goals, phone tests. At 6 PM: if all of it works, add extras, in this order: more languages, Voice Agents, leak finder, Dictate, merchant matching, statement import | Features frozen at night |
| 29 Dec | Full test by 2 PM, video by 5 PM, submit by 8 PM | Stage: Shipped |

**If we still run late,** cut goals, then receipts, then the coach. Never cut the money tests, the live link or the video.

## 8. Main risks

| Risk | Answer |
|---|---|
| Which apps announce outgoing UPI payments is unverified | Use the test APK on a real phone on 26 Dec. Bank SMS, voice and typing are the fallbacks |
| Free hosting sleeps after 15 idle minutes and takes about a minute to wake | Always-on hosting from 27 Dec, or a page with a recorded demo while it wakes, hosted separately because the sleeping server cannot show it |
| Judges or strangers use up the Sarvam credit | Daily cap, limits per visitor, labelled recordings |
| Many agents break each other's work | Fixed formats, separate folders and worktrees, small merges, one named owner for joining |
| Waiting for a person to approve every push stalls eight agents | Agree one approval rule on the first day (section 9) |
| Times in this plan are estimates | Check progress each evening and cut early |

## 9. What only people can do

| When | Job |
|---|---|
| 25 Dec, before midnight | Approve this plan. Create the public GitHub repo and approve the first push. Agree how pushes and merges are approved |
| 26 Dec, by noon | Sarvam account, key and credit. Hosting account. Approve the daily spending cap; until then the cap is zero and the demo has no live speech. Decide on always-on hosting |
| 26-28 Dec | Test on a real Android phone. Record short voice samples. Check wording in each language |
| Every day | Social posts, each showing real progress. Stage updates |
| 29 Dec | Film the phone part of the video, send the feedback form, submit |

## 10. Done means

- On a real phone, one payment becomes one correct entry. A repost, an OTP and a scam add nothing.
- The main flow, voice, receipts and Buy or Wait pass end to end on the live link.
- Every edge case in the brief has a passing test or is listed as a known gap in the README.
