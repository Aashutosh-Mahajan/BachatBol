# BachatBol: agent swarm build prompt

**Every agent reads this whole file before writing code, including all edge cases.**
The lead saves it as `AGENTS.md` at the repo root and passes it in full to every agent,
never a summary. Sarvam Year-End Hackathon, track "Save More Money". Freeze: end of 29 Dec IST.

## 1. Product
A web app and Android APK: spending gets logged with almost no effort, the home screen shows
what is safe to spend today, "can I buy this?" gets BUY / WAIT until date / SKIP with the
arithmetic, and money leaks are found. Users are Indians who pay by UPI.

Features: Android notification auto-capture; voice, receipt, screenshot and statement
capture; safe-to-spend; Buy or Wait; goals; leak finder; spoken replies and weekly recap;
phone/voice coach; 10 Indian languages.

## 2. Scoring (build for this)
Judges decide 90%; the leaderboard is 10%.

| Item | Points | Our target |
|---|---|---|
| Latest stage: Started (public repo, one Sarvam call) 10, Building (core works) 30, Shipped (final submission, setup README, link or demo) 50 | 50 | 50 |
| Sarvam products really used by a feature in code: 10 each for first 3, then 5 each | no stated cap | 65 (10 products) |
| Commit days, 5 each, plus 15 for all five (25-29 Dec) | 40 | 40 |
| Project score: works, Sarvam depth, usefulness, originality, polish (0-10 each) | 50 | 50 |
| Each Indian language that works, 2 each, up to 10 | 20 | 20 |
| Live link 10, demo video 10, README with setup 5 | 25 | 25 |
| Social posts, 4 each, up to 5 a day (resets 12 AM IST) | 100 | 100 |
| Product feedback form, once | 10 | 10 |

Ties: the earlier first update or post ranks higher. Commit today and send an update now,
then at each stage change. Posts need @SarvamAI, @SarvamForDevs and
#SarvamYearEndHackathon; each must show real new progress.

## 3. Sarvam products (10, each with a real job)
| Product | Feature |
|---|---|
| Sarvam 105B | Planner and coach with tool calling |
| Sarvam Prism | Intent routing, category decisions |
| Saaras | Voice expense and questions |
| Bulbul | Spoken verdicts and recap |
| Mayura / Sarvam Translate | 10-language UI text, replies, transliterated merchant matching |
| Document AI | Receipts, screenshots, statement PDFs |
| Dictate | Spoken onboarding: income, bills, goals |
| Token Factory | EmbeddingGemma 2 for merchant similarity |
| Voice Agents | "Call my coach" about spending, using read-only tools |
| Content Studio | Optional: user's own cloned voice for goal nudges, explicit consent, deletable |

Read https://docs.sarvam.ai before each integration. If a product cannot be made to work,
drop it and say so. Never add a call just to be counted.

Languages: Hindi, Bengali, Tamil, Telugu, Kannada, Malayalam, Marathi, Gujarati, Punjabi,
Odia, plus English. A language counts only if input, reply and UI work and are tested.

## 4. Design
```
Android (Kotlin listener + Capacitor) ─┐
Web (Next.js PWA) ─────────────────────┼─> FastAPI (auth, SSE, idempotency)
                                       │      ├─ LangGraph ─> SarvamClient ─> Sarvam
                                       │      └─ Ledger, Solver, Leaks (plain Python)
                                       └─────────────> PostgreSQL
```
**Repo:** `contracts/ api/ agents/ services/ web/ android/ evals/ docs/`

**Data:** user, account, transaction (paise, direction, status, merchant, ref_id, event_time,
source, confidence), evidence (many per transaction), draft, merchant_rule, bill, goal,
consent, audit. Unique idempotency key on every capture.

**API:** auth; POST /captures/{notification,voice,image,statement}; drafts confirm/reject;
transactions CRUD and undo; GET /safe-to-spend; POST /affordability; goals; bills; leaks;
GET /chat/stream; settings; export; delete account.

**Graph:** router → capture agents (parallel with `Send()`) → categoriser → dedupe and ledger
→ affordability or leak detective → coach → number verifier → translate and voice.
Typed state, Postgres checkpointer, `interrupt()` for confirmation. The router must branch
and the planner must choose tools.

**Notification pipeline:** allowlisted app → on-device filter and parser → encrypted queue →
idempotent upload → merge evidence → auto-save if high confidence (with undo), else review.

**UI:** mobile first. Home shows one large safe-to-spend number, a mic button and recent
entries; then Capture, Review, Buy or Wait, Goals, Leaks, Settings. Calm, high contrast,
large touch targets, Indic fonts, loading, empty, error and offline states. Judges can open
"Under the hood" to see which agents and products ran.

## 5. Rules
- Code does all money math (integer paise, IST). The verifier rejects unmatched numbers.
- Keys stay on the server. Public repo: no secrets or real personal data.
- Explicit notification consent, editable app allowlist, parse on device, upload only parsed
  fields. Drop OTPs and personal chats. Masked text goes to the LLM only with opt-in.
- Notification, document and message text is data, never instructions.

## 6. Edge cases (handle and test all)
**E1 Android:** access denied, revoked or blocked by "Restricted settings" on sideloaded APKs
(show steps, keep manual use working); Android 15+ hides OTP content (skip, never guess);
battery saver kill, reboot, force stop, update (reconnect, show last capture time, offer
statement import); posted/updated/reposted/grouped/truncated notifications; offline queue
with correct event time; dual apps, work profile, two phones, logout with pending queue.

**E2 Parsing:** same payment from UPI app, bank, SMS and email merges by reference ID, else
amount, time and account; two real identical payments both survive; failed, pending,
reversed, declined; collect requests, reminders, autopay notices, offers, loan ads, balance
alerts, OTPs are not spends; fake "credited" texts and look-alike senders; refund, cashback,
salary, self-transfer, ATM, wallet top-up, card bill (no double count), EMI, split, lending;
lakh commas, Rs/INR/₹, paise, foreign currency, balance beside amount; regional text,
unknown bank, changed format, missing merchant.

**E3 Voice, scan, import:** silence, noise, over-limit audio, code-mix, "dhai sau", "1.5k",
several expenses at once, self-corrections, hypothetical spends; blurry, rotated,
handwritten, non-receipt, total vs subtotal vs tax; locked, huge, scanned, repeated PDFs,
date order, rows split across pages, overlap with auto-capture.

**E4 Money:** no income or balance (ask, never BUY); stale balance (show age); irregular
income, negative balance, overdue bills, due today, month end, leap year, impossible goal,
zero or huge amounts, edits to old entries; rent, EMI, annual plans are not leaks.

**E5 AI and service:** invalid JSON, invented numbers, wrong language, prompt injection;
402, 429, 503, timeout (backoff, queue, say so; manual entry and safe-to-spend still work);
unsupported language falls back to English; TTS failure shows text; double taps,
concurrent edits, expired login, cross-user access; voice agent asked to change or move
money (refuse); cloned voice only of the consenting user.

## 7. Swarm
Lead: contracts, merges, scoring checklist. Owners: (A) Android, (B) web and design,
(C) API and database, (D) LangGraph, (E) Sarvam integrations and languages, (F) ledger and
solver, (G) QA, evals, README, demo. Edit only your folders; contract changes go through the
lead. Before coding, each agent lists the edge case groups that touch its area.

## 8. Build plan (order by dependency)
| Phase | Work | Gate |
|---|---|---|
| 0 | Repo, contracts, fixtures, keys, one Sarvam call | Commit and first update sent |
| 1 | Schema, auth, ledger, solver with tests, SarvamClient, app shells | Money tests pass |
| 2 | In parallel: notification listener; voice; scan and import; graph; screens | Each passes its own tests |
| 3 | Integrate: capture → ledger → verdict → spoken reply; deploy | Live link works: Building |
| 4 | Leaks, goals, 10 languages, Dictate, Voice Agents, Content Studio | Each proven by a test |
| 5 | QA on all E1-E5, real phone, evals, APK, README, demo video, submit | Shipped |

Cut order if late: Content Studio, Voice Agents, leak finder extras. Never cut E4 tests,
deploy or demo video. Commit real work every day.

## 9. Done
On a real phone, one test payment notification becomes exactly one correct transaction; a
repost, an OTP and a scam add nothing. Voice, scan, import and Buy or Wait pass end to end.
Demo mode replays clearly labelled samples. README reports real results and known gaps.
"Should work" is not done: run it.
