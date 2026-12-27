# BachatBol

**Know what is safe to spend today, and ask before you buy.**

BachatBol is a money helper for people in India who pay by UPI. It logs spending with very little typing, shows one
number that is safe to spend today, and answers "can I buy this?" with **BUY**, **WAIT** until a date, or **SKIP**,
always with the sums. It works in English and ten Indian languages.

[**Try the live demo**](https://bachatbol.vercel.app) (sample data, no sign-up) ·
[Watch the 55-second film](https://x.com/MRTAG08/status/2136800803579130148) ·
[Run it yourself](#run-it)

| Home | Buy or Wait | Leaks |
|---|---|---|
| ![Home screen: ₹1,900 is safe to spend today](docs/images/home.png) | ![Answer screen: WAIT until 5 January 2027 for a ₹25,000 phone](docs/images/buy-or-wait.png) | ![Leaks screen: ₹8,844 a year could be kept](docs/images/leaks.png) |

Built for the Sarvam Year-End Hackathon, track "Save More Money". All data in the pictures and the demo is invented.

## What it does

- **Safe to spend today.** One amount, after bills, goals, a buffer and daily essentials, spread until payday.
- **Buy or Wait.** Type or say an item and its price. If income or balance is missing, it asks instead of guessing.
- **Easy logging.** Speak a payment, or add a receipt photo, UPI screenshot or bank statement. You check every payment before it is saved.
- **One payment, counted once.** The UPI app and the bank both send an alert; BachatBol keeps one entry.
- **Money leaks.** Repeated small payments, forgotten subscriptions and fees, with their yearly cost.
- **Plans.** Goals, bills, a 30-day forecast and a weekly recap.
- **A coach.** Ask by typing, by voice, or on a spoken call. It can only read your figures. It cannot move money.

## What is live

The code on `main` is newer than the live site.

| Live at [bachatbol.vercel.app](https://bachatbol.vercel.app) | In the code, not live yet |
|---|---|
| Safe to spend, Buy or Wait, spending, leaks, forecast, goals, bills, review | Coach by typing, voice or call |
| Spoken entry, spoken setup, receipts, bank statements | UPI screenshots and suggested categories |
| Screens in 11 languages; spoken answers in English and Hindi | Spoken answers in all 11 languages |
| Private accounts with a recovery code | Editing payments, weekly recap, data export, reminders in your own voice |

The Android app opens the web app. Reading payment alerts is written and unit tested but switched off, because it has
not been checked on a real phone. [docs/features.md](docs/features.md) lists every feature and its state.

## How it uses Sarvam

| Product | Job in BachatBol | Code |
|---|---|---|
| Saaras | Turns a spoken payment or question into text | `agents/voice/`, `api/voice.py` |
| Bulbul | Speaks answers and the recap | `agents/sarvam/`, `api/speech.py` |
| Dictate | Fills in income, bills and goals from one recording | `agents/voice/`, `api/setup_voice.py` |
| Document AI | Reads receipts, screenshots and statements | `agents/documents/`, `api/documents.py` |
| Sarvam 105B | Chooses which figures to look up, and adds advice without numbers | `agents/team/`, `agents/graph/` |
| Prism | Works out what a question is about, and suggests categories | `agents/team/`, `agents/shops.py` |
| Token Factory | EmbeddingGemma 2 compares shop names; a backup model steps in for the coach | `agents/shops.py`, `agents/team/` |
| Voice Agents | The spoken call with the coach | `api/call_routes.py`, `web/components/CallPanel.tsx` |
| Content Studio | Goal reminders in your own voice, only with your consent | `api/own_voice.py` |

Each was tried with real Sarvam calls on invented data. [The results, good and bad, are here](docs/testing.md#results-of-real-sarvam-calls).

## How it works

```mermaid
flowchart LR
  I[Voice, receipt, statement,<br/>alert or typing] --> D[Draft to check]
  D --> L[Ledger<br/>one entry per payment]
  L --> M[Money rules<br/>plain Python]
  M --> A[Answer from a<br/>prewritten sentence]
  A --> O[Screen and voice]
  Q[Question] --> C[Coach agents<br/>read only]
  C --> M
```

- **AI never does the money maths.** Plain Python does it in whole paise, and fills the amounts into prewritten sentences.
- **Advice with a number in it is dropped.** The calculated answer still appears.
- **It works when Sarvam does not.** Typed entries, safe to spend and verdicts need no AI.

Built with Next.js, FastAPI, PostgreSQL, LangGraph and Kotlin. More in [docs/architecture.md](docs/architecture.md).

## Run it

You need Docker with Compose, and `openssl`. From the repository root, in Bash:

```bash
export DB_ADMIN_PASSWORD="$(openssl rand -hex 24)"
export APP_PASSWORD="$(openssl rand -hex 24)"
docker compose -f docker-compose.yml -f api/integration.yml up --build -d --wait
```

The first build takes a few minutes. Then open <http://127.0.0.1:8000>.

This runs without any key, with the Sarvam features off. To turn them on, copy [.env.example](.env.example) to `.env`,
add your Sarvam key, the daily limits and the `NEXT_PUBLIC_` switches, and run the last command again. Those features
cost money. `.env` is ignored by git; never commit it.

To stop the app and delete its data:

```bash
docker compose -f docker-compose.yml -f api/integration.yml down -v
```

The database keeps the passwords from its first start. Use the same two values again, or run the stop command first.

### Try it in a minute

1. Press **Try demo**. Safe today starts at ₹1,900.
2. Under **Sample alerts**, send the UPI payment. Safe today drops to ₹1,400.
3. Send the same alert again, then the bank's copy. Nothing changes: it is still one payment.
4. Send the OTP and the scam message. Nothing is added.
5. Open **Buy or Wait** and ask about the headphones, the ₹25,000 phone and the scooter: BUY, WAIT and SKIP.
6. Switch to हिन्दी.

### Check it

With the app running, and Python 3.12:

```bash
python3 -m venv .venv
.venv/bin/pip install -r contracts/requirements.txt
.venv/bin/python evals/e2e/run_e2e.py --base-url http://127.0.0.1:8000
```

This makes 61 checks through the public API. GitHub runs the same steps from a clean copy. On 27 December 2026, 960
server tests also passed, with one skipped, along with 189 format checks and 30 web test scripts.
[docs/testing.md](docs/testing.md) explains how to run them.

## Privacy and safety

- Nothing from a private account goes to Sarvam until you allow it. BachatBol does not keep recordings or uploaded files. Sarvam keeps a recording of a call with the coach, and the app says so first.
- Raw alert messages are refused by the server. OTPs and personal messages are not used.
- Each account's rows are kept apart in the database, and deleting an account deletes its data.
- Keys stay on the server. Everything in this repository is made up.

## Known gaps

- Fluent readers have not checked the nine newer languages (all except English and Hindi).
- Voice has only been tested with computer voices, not people.
- The call with the coach has not been tested with real account figures. Its agent can only reach this code after it is deployed ([docs/voice-agent.md](docs/voice-agent.md)).
- Payment alerts have not been checked on a real Android phone. In the demo you send sample alerts by hand.
- Unclear rows in a bank statement are left out. The newer code says how many; the live site does not.
- The email sign-in accounts are for sample data only.

## Find your way around

| Folder | Contents |
|---|---|
| `web/` | Next.js web app |
| `api/` | FastAPI server, database, sign-in and uploads |
| `services/` | Ledger and money rules |
| `agents/` | Sarvam client, coach, voice and document readers |
| `contracts/` | Shared data formats and prewritten sentences |
| `android/` | Android app and payment alert parser |
| `evals/` | Invented samples and the end-to-end check |

Guides: [features](docs/features.md) · [architecture](docs/architecture.md) · [API and settings](docs/api.md) ·
[testing](docs/testing.md) · [hosting](docs/deploy.md) · [voice agent](docs/voice-agent.md) ·
[original plan](docs/PLAN.md) · [brief for our AI coding agents](AGENTS.md)
