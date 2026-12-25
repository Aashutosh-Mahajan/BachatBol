# BachatBol

Log UPI spending with almost no effort, see what is safe to spend today, and ask
"can I buy this?" to get BUY, WAIT or SKIP with the arithmetic, spoken in your language.

Built for the Sarvam Year-End Hackathon, track "Save More Money".

**Status, 25 Dec 2026:** planning is finished and no features are built yet. Setup steps, a
live link and test results will be added here as they become real.

- [AGENTS.md](AGENTS.md): the product brief, including the edge cases
- [docs/PLAN.md](docs/PLAN.md): the build plan, money rules and schedule

## How it will work

1. The Android app reads payment alerts on the phone and uploads only parsed fields, never the message text. OTPs and unknown senders are dropped on the phone.
2. The server keeps one entry per payment, even when a UPI app and a bank both announce it.
3. Plain Python does all the money maths, in whole paise. AI models never produce an amount you see.
4. Sarvam models handle speech, language, receipts and coaching. Typed entries and safe-to-spend keep working if Sarvam is down.

## Try the end-to-end check

It uses only the public API and made-up data, and needs Python 3.12.

```bash
pip install -r contracts/requirements.txt
python evals/e2e/run_e2e.py --base-url http://localhost:8000
python -m pytest evals   # checks the samples themselves, no server needed
```

It starts a demo session, sends the samples in `evals/demo/samples.json`, and checks the totals, verdicts, retries and speech fallback, and that every reply matches `contracts/`. It needs a running server, which is not in the repo yet.

## Folders

| Folder | Contents | State |
|---|---|---|
| `contracts/` | Shared data formats | Tested |
| `services/` | Ledger and money rules | Planned |
| `api/` | FastAPI server and database | Planned |
| `agents/` | Sarvam client and coach | Planned |
| `web/` | Web app | Planned |
| `android/` | Android app and alert reader | Planned |
| `evals/` | Demo samples and end-to-end check | Written, waiting for a server |

## Privacy

Everything in this repo is made up: no real messages, people or payments. Keys stay on the server and are never committed.
