# Testing

The commands below never call Sarvam and cost nothing. They use fakes and invented data. The real Sarvam runs we did by hand
are under [Results of real Sarvam calls](#results-of-real-sarvam-calls).

## End to end

Follow the quick start in the [README](../README.md), then run the 61 checks in `evals/e2e/run_e2e.py`. GitHub does the
same from a clean copy in [quickstart.yml](../.github/workflows/quickstart.yml).

## Python

Use Python 3.12 from the repository root. The API tests need an empty PostgreSQL 17 database; see
[api/README.md](../api/README.md#local-python-and-tests) for creating it and setting `TEST_DATABASE_URL`.

```bash
python -m pip install '.[test]' -r agents/graph/requirements.txt
python -m pytest -q api/tests contracts
python -m pytest -q services agents evals
```

## Shared formats

```bash
python -m contracts.export --check
(cd contracts && npm ci && npm test && npm run typecheck)
```

## Web

Node 22:

```bash
cd web
npm ci
for t in $(node -p "Object.keys(require('./package.json').scripts).filter(s=>s.startsWith('test:')).join(' ')"); do npm run -s "$t" || exit 1; done
npm run build
npx tsc --noEmit
```

## Android

See [android/app/README.md](../android/app/README.md).

## Receipts, statements and voice

`evals/files/` holds invented receipts, statements and spoken lines with the right answers.
Its [README](../evals/files/README.md) explains the fake reader. The real readers refuse to run unless two flags
and a key are given, because those calls cost money. The results of our real runs are below.

## Results of real Sarvam calls

### New features, 27 December 2026

Invented data, computer voices, one try each unless noted.

| Feature | Result |
|---|---|
| Coach, one buying question in each of 11 languages, twice | 22 of 22 gave the right verdict with advice that passed every check. Answers took 4 to 7 seconds. No empty replies from Sarvam 105B |
| Spoken spend in 11 languages | 11 of 11 amounts right. In Tamil the word for tea was misheard, so its category was wrong |
| Spoken setup | Income, bill and goal right |
| UPI screenshot | Amount, shop and date right. When the payment was already saved, nothing was added |
| Receipts and statements | 2 of 2 receipts, 6 of 6 rows in one column, 12 of 12 in two columns |
| Suggested categories | Right for 3 unknown shops. None offered for a person's name |
| Call with the coach | The same question in English and ten Indian languages: 11 of 11 understood, with the right sample amount in the right language. Telugu connected on the second try. A request to send money was refused. The button on the screen worked in a browser. Real figures by voice are not tested yet |
| Weekly recap and goal reminder in your own voice | Sound came back; nobody has judged how it sounds |

### Before the live release, 26 December 2026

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

### What these results leave open

- The clips were computer voices, not people speaking into phones.
- Two-column statements were tested with one real sample. A salary row in it was labelled as a refund; its amount and direction were right. Where a statement prints no balance, a misread amount cannot be noticed, so check it in Review.
- How alike two shop names must be before a category is suggested rests on 17 invented pairs.

## What tests cannot tell us yet

- How well real speech from people on phones is understood.
- Whether the nine Beta languages read naturally.
- How the Android app behaves on a real phone.
