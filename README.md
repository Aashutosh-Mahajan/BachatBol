# BachatBol

Log UPI spending with almost no effort, see what is safe to spend today, and ask
"can I buy this?" to get BUY, WAIT or SKIP with the arithmetic, on screen and spoken in English or Hindi.

**Live demo: <https://bachatbol.vercel.app>** (sample data, no sign-up)
**Film, 55 seconds: <https://x.com/MRTAG08/status/2136800803579130148>**

Built for the Sarvam Year-End Hackathon, track "Save More Money".

| Home | Buy or Wait | Leaks |
|---|---|---|
| ![Home screen: ₹1,900 is safe to spend today](docs/images/home.png) | ![Answer screen: WAIT until 5 January 2027 for a ₹25,000 phone](docs/images/buy-or-wait.png) | ![Leaks screen: ₹8,844 a year could be kept](docs/images/leaks.png) |

Pictures of the live demo on 26 December 2026. All data in them is invented.

## Status, 26 December 2026

| Part | State |
|---|---|
| Safe to spend, Buy or Wait, spending, leaks, forecast, goals, bills, review | Live |
| Spoken answers in English and Hindi | Live, with a daily limit. After it, answers stay as text |
| Screens in Hindi and nine more Indian languages | Live. Bengali, Tamil, Telugu, Kannada, Malayalam, Marathi, Gujarati, Punjabi and Odia are marked Beta: no fluent reader has checked them |
| Private accounts with a recovery code, email sign-in for fixed demo accounts, privacy pages | Live |
| Spoken entry and spoken setup | Live, with a daily limit. Tested with computer voices, not yet with people |
| Receipts and bank statements, one or two columns | Live, with a daily limit. Every payment waits in Review until you confirm it |
| A coach for typed questions | Built, switched off on the live site: in its last test Sarvam 105B sent back an empty reply |
| Android app | In the code. Today's build opens the web app. Reading payment alerts is written and unit tested, but switched off. An earlier signed build was opened on one Samsung phone with sample data. Not on Google Play |

### In the code, not live yet, 27 December 2026

Tested with real Sarvam calls on invented data (results below), but not by people speaking into phones, and the Android alerts not on a real phone.

- The coach runs as a LangGraph graph. It can stop to ask for a price, then continue, and it takes spoken questions.
- Spoken entries, coach questions and refusals work in all eleven languages.
- UPI screenshots, next to receipts. A statement now says how many unclear rows were left out.
- Categories: edit or delete a payment, shops you marked are remembered, and Sarvam can suggest a category for the others. Only shop names are sent, and nothing is saved until you tap it.
- A weekly recap to read or hear, and an export of your data.
- Android payment alerts in a separate build, off by default ([android/app/README.md](android/app/README.md)).

[docs/features.md](docs/features.md) lists every feature with its state.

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

## Documentation

| Read | For |
|---|---|
| [docs/features.md](docs/features.md) | What each feature does, and whether it is live |
| [docs/architecture.md](docs/architecture.md) | How the parts fit together, and the safety rules |
| [docs/api.md](docs/api.md) | Calling the API, settings and limits |
| [docs/testing.md](docs/testing.md) | Running every test |
| [docs/deploy.md](docs/deploy.md) | Hosting |
| [docs/PLAN.md](docs/PLAN.md) | The original plan, with the money formulas |
| [AGENTS.md](AGENTS.md) | The product brief our AI coding agents worked from |

## Sarvam

| Product | Use | Code | State |
|---|---|---|---|
| Bulbul | Speaks the answer | `agents/sarvam/`, `api/speech.py` | Live in English and Hindi |
| Sarvam 105B | Drafted the nine newer languages from our own fixed texts, and translated them back as a check | `contracts/sentences.json`, `web/lib/` | Done, waiting for fluent readers |
| Sarvam 105B | Coach advice, with no numbers in it | `agents/team/`, `agents/graph/` | Switched off on the live site after an empty reply in the last test |
| Saaras | Turns a spoken entry into a draft to review | `agents/voice/`, `api/voice.py` | Live |
| Dictate | Fills in income, bills and goals from one recording | `agents/voice/`, `api/setup_voice.py` | Live |
| Document AI | Reads receipts and statements into drafts | `agents/documents/`, `api/documents.py` | Live |
| Prism | Works out what a question is about | `agents/team/` | Tested, switched off with the coach |
| Token Factory | A backup model chooses which figures to look up when Sarvam 105B fails | `agents/team/` | Tested, switched off with the coach |
| Prism and EmbeddingGemma 2 | Suggest a category for a shop you have not marked | `agents/shops.py`, `api/shop_routes.py` | Tested, not live yet |

### Real tests of the code that is not live yet, 27 December 2026

Invented data, computer voices, one try each unless noted.

| Feature | Result |
|---|---|
| Coach, one buying question in each of 11 languages, twice | 22 of 22 gave the right verdict with advice that passed every check. Answers took 4 to 7 seconds. No empty replies from Sarvam 105B |
| Spoken spend in 11 languages | 11 of 11 amounts right. In Tamil the word for tea was misheard, so its category was wrong |
| Spoken setup | Income, bill and goal right |
| UPI screenshot | Amount, shop and date right. When the payment was already saved, nothing was added |
| Receipts and statements | 2 of 2 receipts, 6 of 6 rows in one column, 12 of 12 in two columns |
| Suggested categories | Right for 3 unknown shops. None offered for a person's name |
| Weekly recap and goal reminder in your own voice | Sound came back; nobody has judged how it sounds |

### Real tests, 26 December 2026

We sent invented files and questions to Sarvam. No real person's data was used.

| Product | Result |
|---|---|
| Document AI | 10 receipt images and 3 statements. All 38 amounts and 38 dates it returned were right. The two images that are not receipts gave nothing. The third statement, printed in two columns, gave no rows, so its 12 payments were missed. After a fix, a second real test read all 12, with the right dates and directions |
| Saaras | 12 of 12 short lines right, in English, Hindi and Hinglish |
| Dictate | One English and one Hindi setup, both filled in correctly |
| Prism, Sarvam 105B and the Token Factory backup | One question each, all three correct. In a later test of the whole coach, Sarvam 105B sent back an empty reply twice, so the coach stays off |

Just before release we sent a few more invented samples through the version that is now live:

| Feature | Result |
|---|---|
| Spoken entry | 2 of 2 amounts right, one English and one Hindi. The Hindi shop name came out wrong |
| Spoken setup | 1 of 1 fully right |
| Receipts | 2 of 2 right |
| Statements | 6 of 6 rows in one column, 12 of 12 in two columns |

The voice clips were computer voices, not people speaking into phones. We have not measured real speech yet.

In the demo, the name of an item you type is never sent to be spoken. The line says "This item" instead.

## Check it

With the app running, and Python 3.12:

```bash
python3 -m venv .venv
.venv/bin/pip install -r contracts/requirements.txt
.venv/bin/python evals/e2e/run_e2e.py --base-url http://127.0.0.1:8000
```

GitHub runs these same steps from a clean copy ([quickstart.yml](.github/workflows/quickstart.yml)). This runs the main flow through the public API with made-up data: 61 checks on totals, verdicts,
retries, privacy and reply formats. Each run uses two of the 100 demo sessions one network can start per hour.
`DEMO_SESSIONS_PER_HOUR` changes that limit.

On 26 December these also passed: 1,007 Python tests and 23 web test scripts, with one more Python test skipped outside Linux.

## Folders

| Folder | Contents |
|---|---|
| `contracts/` | Shared data formats and prewritten sentences |
| `services/` | Ledger and money rules |
| `api/` | FastAPI server, database, sign-in, speech, voice and document endpoints |
| `agents/` | Sarvam client, coach, voice and document readers, and their checks |
| `web/` | Next.js web app |
| `android/` | Android app and its payment alert parser |
| `evals/` | Sample alerts, invented receipts and statements, and the end-to-end check |

## Known gaps

- Fluent readers have not checked the wording in the nine newer languages.
- The coach is still off on the live site.
- The live site does not read UPI screenshots yet, and its statement panel is in English and Hindi only.
- How alike two shop names must be before a category is suggested rests on only 17 invented pairs.
- The voice call with the coach is off. In real calls with computer-spoken questions, the agent understood English and all ten Indian languages, gave the sample figure correctly each time and refused to send money. The button on the screen worked in a browser. Real figures by voice are not tested: the agent's tools can only reach this code after it is online ([docs/voice-agent.md](docs/voice-agent.md)).
- The published Android build does not read payment alerts, and they have not been checked on a real phone. In the demo you send sample alerts by hand.
- Two-column statements have been tested with one real sample. Rows that are not clear are left out; the app says this can happen, but not how many. Where a statement prints no balance, a misread amount cannot be noticed, so check it in Review.
- A salary row in that sample was labelled as a refund. Its amount and direction were right.
- Voice has only been tested with computer voices.
- The email accounts are for sample data only. Do not put real financial details in them.

## Privacy

Everything in this repo is made up: no real messages, people or payments. Keys stay on the server and are never committed.
