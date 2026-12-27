# API

The full list of endpoints, request and response types, and the rules for retries and versions is in
[contracts/README.md](../contracts/README.md). `contracts/models.py` is the source, and examples of each message are
in `contracts/examples/valid/`. This page shows how to start and how to configure a server.

## First calls

With the app running from the README's quick start:

```bash
API=http://127.0.0.1:8000
TOKEN=$(curl -fsS -X POST $API/demo/session | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')

curl -fsS -H "Authorization: Bearer $TOKEN" "$API/safe-to-spend?language=en-IN"

curl -fsS -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -H "Idempotency-Key: $(python3 -c 'import uuid; print(uuid.uuid4())')" \
  -d @contracts/examples/valid/AffordabilityRequest.headphones.json "$API/affordability"
```

A demo session holds invented data and ends after 24 hours. Amounts are in paise: `190000` is ₹1,900.
A development server also shows interactive docs at `/docs`. They are off in production.

## Settings

All settings are environment variables. The Sarvam features are off until their caps are set.

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | required | PostgreSQL address, with a role that cannot skip row security |
| `ALLOWED_ORIGINS` | empty | Web addresses allowed to call the API, separated by commas |
| `SARVAM_API_KEY` | unset | Needed for any Sarvam call. Keep it in a secret store |
| `SARVAM_DAILY_CAP_PAISE` | 0 | Most that may be spent on Sarvam per day, all features together |
| `VOICE_DAILY_CAP_PAISE` | 0 | Part of that for spoken entry |
| `DICTATE_DAILY_CAP_PAISE` | 0 | Part of that for spoken setup |
| `OWN_VOICE_DAILY_CAP_PAISE` | 0 | Part of that for goal reminders in the person's own voice |
| `CALL_DAILY_CAP_PAISE` | 0 | Part of that for calls with the coach |
| `VOICE_AGENT_API_KEY`, `_ORG_ID`, `_WORKSPACE_ID`, `_APP_ID`, `_VERSION` | unset | The voice agent for calls. Without all five, calls are off. Keep the key in a secret store |
| `DOCUMENTS_DAILY_CAP_PAISE` | 0 | Part of that for receipts and statements |
| `DOCUMENT_FINGERPRINT_KEY` | random | Set one fixed secret, or the same file can be read and charged twice |
| `COACH_DAILY_CAP_PAISE` | a quarter of the shared limit | Part of that for the coach. One network may use a fifth of it |
| `AGENTS_PER_USER_PER_HOUR`, `AGENTS_PER_IP_PER_HOUR` | 20, 300 | Questions that may use AI. After that, code answers |
| `DEMO_SESSIONS_PER_HOUR` | 100 | Demo sessions per network |
| `LOGIN_EMAILS`, `LOGIN_PASSWORD_HASH` | unset | Email sign-in for fixed accounts. Off unless both are set |

[api/README.md](../api/README.md) has the remaining limits and the reasons behind them.
