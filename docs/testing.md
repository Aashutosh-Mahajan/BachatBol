# Testing

No test below calls Sarvam or costs money. They use fakes and invented data.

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
and a key are given, because those calls cost money. The results of our real runs are in the main README.

## What tests cannot tell us yet

- How well real speech from people on phones is understood.
- Whether the nine Beta languages read naturally.
- How the Android app behaves on a real phone.
