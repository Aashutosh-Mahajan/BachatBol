# Architecture

```mermaid
flowchart LR
  subgraph Phone and browser
    W[Web app<br/>Next.js static export]
    A[Android app<br/>opens the web app]
  end
  W -->|HTTPS, bearer token| API[FastAPI on Cloud Run]
  A --> W
  API --> R[Money rules and ledger<br/>plain Python]
  API --> DB[(PostgreSQL)]
  API --> C[Sarvam client<br/>daily spending cap]
  C --> S[Sarvam APIs]
```

The web app is a set of static files on Vercel. It calls the API directly. The API holds the Sarvam key; the
browser never sees it.

## Where things are

| Part | Folder | Job |
|---|---|---|
| Contracts | `contracts/` | Every message format, and every sentence that states a verdict or an amount |
| Money rules | `services/` | Ledger, safe to spend, Buy or Wait, forecast, leaks. No network, no AI |
| API | `api/` | Sign-in, storage, limits, uploads, speech |
| Agents | `agents/` | Sarvam client, question planner, coach, voice and document readers |
| Web | `web/` | Screens |
| Android | `android/` | App shell and payment alert parser |
| Checks | `evals/` | Sample data and the end-to-end check |

## One payment, many alerts

1. An alert arrives as parsed fields. The API refuses anything with raw message text in it.
2. The ledger compares it with earlier payments: reference number first, then amount, time and account.
3. The result is saved, merged into an existing payment, ignored as a repeat, or sent to **Review** when unclear.
4. Safe to spend is worked out again from the ledger.

## Buy or Wait

`services/` compares the price with the money left after bills, goals, a buffer and daily essentials. It returns
BUY, WAIT, SKIP, or ASK when income or balance is missing or too old. The formulas are in
[PLAN.md, section 3](PLAN.md#3-money-rules).

## How AI is kept away from the numbers

- All amounts are whole paise and all sums are Python.
- A line with a verdict or an amount is a prewritten sentence from `contracts/sentences.json`, filled in by code.
- For a typed question to the coach (switched off on the live site), Sarvam Prism picks the topic and Sarvam 105B picks which read-only figures to look up.
  If 105B fails, a Token Factory model does that step. If that fails too, plain code does it.
- The coach may add advice in words. Advice containing any number, date, currency or opposite verdict is dropped,
  and the prewritten answer still appears.
- The agents have no tool that changes data or moves money. A request to move money is refused before any model runs.
- Voice, receipts and statements only create drafts or suggestions. A person confirms them.

## Privacy and safety

- Each account's rows are separated in the database (row-level security), and the API refuses to start with a role
  that could skip this.
- Only hashes of session tokens and recovery codes are stored.
- A private account's text, voice, images and statements each need consent before anything goes to Sarvam.
- Uploaded files, audio, PDF passwords and raw document text are not stored by our API.
- Every Sarvam call reserves its cost first. When the daily cap is reached, answers continue as text.
- Every change carries an idempotency key, so a double tap or a retry is counted once.
