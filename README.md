# BachatBol

Log UPI spending with almost no effort, see what is safe to spend today, and ask
"can I buy this?" to get BUY, WAIT or SKIP with the arithmetic, in English or Hindi.

Built for the Sarvam Year-End Hackathon, track "Save More Money".

**Status, 25 Dec 2026:** the main flow works in a browser on your own computer, with sample data.
There is no public link yet. Spoken answers are built but switched off until a Sarvam key and a
daily spending cap are set, so answers appear as text. The Android app is in progress.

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

The rules and formulas are in [docs/PLAN.md](docs/PLAN.md). The product brief is [AGENTS.md](AGENTS.md).

## Sarvam

| Product | Use | Code | State |
|---|---|---|---|
| Bulbul | Speaks the verdict | `agents/sarvam/client.py`, `api/speech.py` | Connected, off until a key and cap are set. Tested against a fake server only |
| Sarvam 105B | Coach advice, with no numbers in it | `agents/graph/` | Built and tested alone, not connected to the app yet |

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

## Folders

| Folder | Contents |
|---|---|
| `contracts/` | Shared data formats and prewritten sentences |
| `services/` | Ledger and money rules |
| `api/` | FastAPI server, database and speech endpoint |
| `agents/` | Sarvam client, coach and its checks |
| `web/` | Next.js web app |
| `evals/` | Sample alerts and the end-to-end check |

## Known gaps

- No real Sarvam call has been made yet, so audio is untested.
- The Hindi wording has not been checked by a fluent reader. No other language is available yet.
- Voice entry, receipts, goals and the Android app are not in this version.

## Privacy

Everything in this repo is made up: no real messages, people or payments. Keys stay on the server and are never committed.
