# BachatBol

Log UPI spending with almost no effort, see what is safe to spend today, and ask
"can I buy this?" to get BUY, WAIT or SKIP with the arithmetic, on screen and spoken in English or Hindi.

**Live demo: <https://bachatbol.vercel.app>** (sample data, no sign-up)

Built for the Sarvam Year-End Hackathon, track "Save More Money".

## Status, 26 December 2026

| Part | State |
|---|---|
| Safe to spend, Buy or Wait, spending, leaks, forecast, goals, bills, review | Live |
| Spoken answers in English and Hindi | Live, with a daily limit. After it, answers stay as text |
| Screens in Bengali, Tamil, Telugu, Kannada, Malayalam, Marathi, Gujarati, Punjabi and Odia | In `main`, not deployed yet. Marked Beta: no fluent reader has checked them |
| Email sign-in for fixed demo accounts, account recovery, privacy pages | In `main`, not deployed yet |
| Spoken entry, spoken setup, receipts and statements | In `main`, switched off on the live site. Tested with real Sarvam calls on invented files |
| Android app that reads payment alerts | Built, not in `main` or on Google Play yet |

## Run it

You need Docker with Compose, and `openssl`. From the repository root, in Bash:

```bash
export DB_ADMIN_PASSWORD="$(openssl rand -hex 24)"
export APP_PASSWORD="$(openssl rand -hex 24)"
docker compose -f docker-compose.yml -f api/integration.yml up --build -d --wait
```

The first build takes a few minutes. Then open <http://127.0.0.1:8000>. To stop it and delete its data:

```bash
docker compose -f docker-compose.yml -f api/integration.yml down -v
```

The database keeps the passwords from its first start. Use the same two values again, or run the
stop command before starting with new ones.

## Try it in a minute

1. Press **Try demo**. Safe today starts at ₹1,900.
2. Under **Sample alerts**, send the UPI payment. Safe today drops to ₹1,400.
3. Send the same alert again, then the bank's copy. Nothing changes: it is still one payment.
4. Send the OTP and the scam message. Nothing leaves the browser. The card shows a recorded result, because the real check belongs on the phone.
5. Open **Buy or Wait** and ask about the headphones, the ₹25,000 phone and the scooter: BUY, WAIT and SKIP.
6. Switch to हिन्दी.

## How it works

1. A payment alert becomes parsed fields. The server refuses raw message text.
2. The server keeps one entry per payment, even when a UPI app and a bank both announce it. Unclear matches go to **Review**.
3. Plain Python does all the money maths, in whole paise. AI models never produce an amount you see.
4. Every line with a verdict or an amount is a prewritten sentence, filled in by code.
5. Typed entries, safe-to-spend and verdicts work without Sarvam.

The rules and formulas are in [docs/PLAN.md](docs/PLAN.md), and the hosting steps in [docs/deploy.md](docs/deploy.md). The product brief is [AGENTS.md](AGENTS.md).

## Sarvam

| Product | Use | Code | State |
|---|---|---|---|
| Bulbul | Speaks the answer | `agents/sarvam/`, `api/speech.py` | Live in English and Hindi |
| Sarvam 105B | Drafted the nine newer languages from our own fixed texts, and translated them back as a check | `contracts/sentences.json`, `web/lib/` | Done, waiting for fluent readers |
| Sarvam 105B | Coach advice, with no numbers in it | `agents/team/`, `agents/graph/` | In the code, not yet confirmed on the live site |
| Saaras | Turns a spoken entry into a draft to review | `agents/voice/`, `api/voice.py` | Tested, switched off on the live site |
| Dictate | Fills in income, bills and goals from one recording | `agents/voice/`, `api/setup_voice.py` | Tested, switched off on the live site |
| Document AI | Reads receipts and statements into drafts | `agents/documents/`, `api/documents.py` | Tested, switched off on the live site |
| Prism | Works out what a question is about | `agents/team/` | Tested, not deployed yet |
| Token Factory | A backup model chooses which figures to look up when Sarvam 105B fails | `agents/team/` | Tested, not deployed yet |

### Real tests, 26 December 2026

We sent invented files and questions to Sarvam. No real person's data was used.

| Product | Result |
|---|---|
| Document AI | 10 receipt images and 3 statements. All 38 amounts and 38 dates it returned were right. The two images that are not receipts gave nothing. The third statement, printed in two columns, gave no rows, so its 12 payments were missed |
| Saaras | 12 of 12 short lines right, in English, Hindi and Hinglish |
| Dictate | One English and one Hindi setup, both filled in correctly |
| Prism, Sarvam 105B and the Token Factory backup | One question each, all three correct |

The voice clips were computer voices, not people speaking into phones. We have not measured real speech yet.

In the demo, the name of an item you type is never sent to be spoken. The line says "This item" instead.

## Check it

With the app running, and Python 3.12:

```bash
python3 -m venv .venv
.venv/bin/pip install -r contracts/requirements.txt
.venv/bin/python evals/e2e/run_e2e.py --base-url http://127.0.0.1:8000
```

This runs the main flow through the public API with made-up data: 61 checks on totals, verdicts,
retries, privacy and reply formats. Each run uses two of the 100 demo sessions one network can start per hour.
`DEMO_SESSIONS_PER_HOUR` changes that limit.

On 26 December these also passed: 903 Python tests (176 for the API and 727 for the rest) and 18 web test scripts.

## Folders

| Folder | Contents |
|---|---|
| `contracts/` | Shared data formats and prewritten sentences |
| `services/` | Ledger and money rules |
| `api/` | FastAPI server, database, sign-in, speech, voice and document endpoints |
| `agents/` | Sarvam client, coach, voice and document readers, and their checks |
| `web/` | Next.js web app |
| `evals/` | Sample alerts, invented receipts and statements, and the end-to-end check |

## Known gaps

- Fluent readers have not checked the wording in the nine newer languages.
- Spoken entry, spoken setup, receipts and statements are still off on the live site.
- Statements printed in two columns are not read yet. Nothing wrong is added, but the payments are missed.
- Voice has only been tested with computer voices.
- The email accounts are for sample data only. Do not put real financial details in them.

## Privacy

Everything in this repo is made up: no real messages, people or payments. Keys stay on the server and are never committed.
