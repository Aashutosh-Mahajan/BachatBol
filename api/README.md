# BachatBol API

Use Python 3.12, PostgreSQL 17 and Node 22 for the shared contract checks.
Run commands from the repository root.

## Start with Docker Compose

Set DB_ADMIN_PASSWORD and APP_PASSWORD to two different random hex strings in the current shell. On Bash with OpenSSL use

```sh
export DB_ADMIN_PASSWORD="$(openssl rand -hex 24)"
export APP_PASSWORD="$(openssl rand -hex 24)"
docker compose up --build -d
curl -fsS http://127.0.0.1:8000/health
curl -fsS -X POST http://127.0.0.1:8000/demo/session
```

Keep the same credentials when reusing the volume. The database init script runs once for a fresh volume. The API binds to loopback on the host. Only the API needs the restricted database role. Treat the demo token as private.

## Local Python and tests

Use a fresh disposable database for tests. With PostgreSQL listening on localhost, run the following in an environment where the administrator can authenticate to psql. Set APP_PASSWORD as above. The bootstrap creates the login once per cluster. Grant it USAGE and CREATE on the public schema of each additional database.

```sh
createdb -h 127.0.0.1 -U postgres bachatbol_test
psql -h 127.0.0.1 -U postgres -d bachatbol_test -f api/init.sql
export TEST_DATABASE_URL="postgresql://bachatbol_api:$APP_PASSWORD@127.0.0.1:5432/bachatbol_test"
python -m pip install '.[test]' -r agents/graph/requirements.txt
python -m pytest -q api/tests contracts
(cd contracts && npm ci && npm test && npm run typecheck)
python -m contracts.export --check
DATABASE_URL="$TEST_DATABASE_URL" python -m uvicorn api.main:create_app --factory
```

Set STATIC_DIR to the exported web directory to serve it on the same origin. The API registers its routes first. For shared Wi-Fi, DEMO_SESSIONS_PER_HOUR defaults to 100 sessions per IP and SPEECH_PER_IP_PER_HOUR to 60 attempts per IP. SPEECH_PER_USER_PER_HOUR stays at 5. These limits reset on the UTC hour. Zero blocks that operation. The independent daily spending cap stays at zero by default. Only trust forwarded IPs from a configured reverse proxy.

Startup applies ordered SQL migrations in one transaction under an advisory lock. Add a new migration for schema changes. Existing migration checksums must match. The application rejects superusers and roles with BYPASSRLS. All tenant queries run in a transaction with a local owner ID. The server derives this ID from a hashed Bearer token. Demo sessions expire after 24 hours.

## Integration boundary

The API uses the task 2 services package for capture, draft decisions, undo, split and money calculations. The user account row serializes changes. Its ledger_snapshot JSON is authoritative for transactions, evidence and draft state. The normalized ledger tables are reserved for later projections. Each mutation and its idempotency response commit together. Client retries must reuse the same UUID key and request.

The database, auth, static pages and request replay tests run independently. Route boundary tests substitute the ledger call. The live ledger test runs when services is in the checkout. Without services, ledger operations return an explicit error. Speech, media and web packaging belong to later integration work. No provider key or spending is needed here.

## Sarvam budget

With agents/sarvam available, inject api.spend_cap.PostgresSpendCapStore(settings, daily_cap_paise=0) into the client. Keep the same approved integer cap across workers. Zero disables reservations. Reserve the maximum charge before dispatch. Settle once on success, release only on confirmed non-billable failure and retain the reservation on ambiguous timeouts. The database charges the original IST day across restarts.

## Integrated demo

Use a clean checkout including services/ and web/. Set the two database passwords as above. From the repository root run

```sh
docker compose -f docker-compose.yml -f api/integration.yml up --build -d --wait
python evals/e2e/run_e2e.py --base-url http://127.0.0.1:8000
```

The integrated image builds the same-origin static site and keeps provider spending disabled. Both images use python -m api.hosting with Uvicorn proxy parsing disabled. The speech endpoint returns owner-scoped template text when audio is unavailable.

Demo sessions expire after 24 hours. Expiry blocks access at once. The data is deleted a little later, while the server handles other requests (see Production limits). Use synthetic data only.

## Separate web and API hosts

Set PORT (default 8000) and ALLOWED_ORIGINS to comma-separated exact browser origins such as https://demo.example without trailing slashes. Empty disables cross-origin access. The web build needs NEXT_PUBLIC_API_BASE set to the direct API origin. GET, POST and PUT use bearer authentication without cookies. Successful speech audio_url is a data URI containing base64 WAV or MPEG. Playback needs no second request. Allow data: in media-src if setting a content security policy.

Only enable DIRECT_CLOUD_RUN=1 for direct run.app traffic after verifying ingress. This requires K_SERVICE and assumes Google appends the visitor as the rightmost X-Forwarded-For address. Missing or malformed final entries share one fallback bucket. Otherwise the socket peer is used. Never use this mode behind Vercel rewrites or an external load balancer. Google documents a different two-address suffix for external load balancers (https://cloud.google.com/load-balancing/docs/https). The direct service suffix still needs confirmation on the target host.

Before public launch use a private test revision with a low demo quota. Change a forged leading forwarded address between requests from one network and verify the limit still triggers. A second network must receive a separate allowance. Keep speech spending disabled.

## Forecast, leaks, spending and the agent team

GET and POST /forecast, GET /spending and GET /leaks only read and never call a model. A demo starts with two months of invented payments (services/demo.py), all before today, so today's numbers do not change.

POST /agents/ask streams server-sent events. The account is read once at the start and no database connection is held while a model works. Nothing goes to Sarvam unless the person agreed to sarvam_text; this includes demos, because a visitor can type anything. AGENTS_PER_USER_PER_HOUR (default 20) and AGENTS_PER_IP_PER_HOUR (default 300) limit model use. After that, or when SARVAM_DAILY_CAP_PAISE is used up, code still answers and reduced_reason says why. Speech and agents share one daily cap. The coach may use COACH_DAILY_CAP_PAISE of it (default a quarter), and one network a fifth of that.

POST /captures/voice is off until VOICE_DAILY_CAP_PAISE is set. It is the part of SARVAM_DAILY_CAP_PAISE that voice may use, and it defaults to 0. While it is 0, or with no SARVAM_API_KEY, the answer is 503 and nothing is counted. VOICE_PER_USER_PER_HOUR (default 10) and VOICE_PER_IP_PER_HOUR (default 60) limit uploads. SARVAM_STT_TIMEOUT_S (default 12) is the time allowed for speech to text. The audio and the transcript are not stored or logged by this API. Sarvam keeps its own copy according to the retention period set in its Data policy, so set that before turning voice on.

POST /setup/voice turns one spoken clip into suggestions for the next income, bills and goals (Sarvam Dictate, then plain Python). It saves none of them: the setup screen shows them, and the person saves with PUT /profile, POST /bills and POST /goals. It takes `file` and an Idempotency-Key, and needs the `sarvam_voice` consent. It is off until DICTATE_DAILY_CAP_PAISE is set, which is its part of SARVAM_DAILY_CAP_PAISE; one network may use a fifth of it. It shares the hourly limits and SARVAM_STT_TIMEOUT_S with /captures/voice. An amount or date is kept only if the word-for-word transcript has it too; anything unclear is null. A key that already worked answers 409, because the suggestions are not stored.

POST /goals/{goal_id}/own-voice speaks one goal reminder in the person's own voice (Sarvam Content Studio, instant voice cloning). It takes `file`, a WAV clip of 5 to 15 seconds, `language` and an Idempotency-Key. The server writes the words from the ledger, in English or Hindi, and leaves the goal's name out, so the voice cannot be made to say anything else. It needs its own consent, `sarvam_own_voice`, in demos too, and reads it from the database again right before the call; a failed read counts as no. The clip is passed on and dropped: this API does not store or log it, and no voice is saved at Sarvam. It is off until OWN_VOICE_DAILY_CAP_PAISE is set, which is its part of SARVAM_DAILY_CAP_PAISE. It shares the hourly limits of /captures/voice. When there is no sound, the text still comes back and audio_error says why. A key that was already used answers 409, because the sound is not stored.

The question is not stored. The answer is, so the same Idempotency-Key returns it. If the visitor leaves, the step already running finishes and no further step starts. A repeated key gets 429 while its first request is still working.

A question about buying something without a price stops and answers with waiting_for "price". POST /agents/answers/{answer_id}/reply continues it. The paused state holds no question text, belongs to one account and is deleted after 24 hours. POST /agents/heard turns a spoken question into text for the person to check; neither the sound nor the text is stored.

POST /calls starts a spoken call with the coach; GET /calls/{id} lists the sentences the agent was given; POST /calls/{id}/end stops it. The agent reads through /call-tools/* with a pass that lasts for one call. It needs sarvam_voice and sarvam_text, and CALL_DAILY_CAP_PAISE. See docs/voice-agent.md.

POST /shops/suggestions suggests categories for up to eight shops that have none. It sends shop names to Sarvam, never amounts, and skips names that look like a UPI ID or a phone number. It needs sarvam_text, uses the coach's budget and limits, and changes nothing: PUT /transactions/{id} saves a choice.

## Private accounts

POST /account creates an empty private account. ACCOUNTS_PER_HOUR defaults to 30 per visitor network per UTC hour. ACCOUNTS_PER_DAY defaults to 1000 across all networks per India calendar day. The server logs a warning at 80% and 100% of the daily account limit. Demo sessions use a separate limit. Use the random account_id as Android ownerId only. Authorization always uses the bearer token. DELETE also accepts a demo token and clears that demo only. Keep the returned bearer token in secure device storage. It has no scheduled expiry. Recovery invalidates all previous sessions. Without the token or a saved recovery code, the account cannot be recovered. The profile and ledger are stored on the server.

DELETE /account with that bearer token removes the account, sessions, ledger, consents, cached replies and user speech quota in one transaction. Shared network limits and global provider spending totals remain. No token is needed in a URL. These endpoints do not enable Android uploads or grant consent.

POST /account/recovery-code with a private bearer token to create or rotate a code. Save the returned code offline. POST /account/recover with recovery_code in the JSON body to consume it and receive a new session. Generate a replacement code from the new session. Both endpoints return no-store responses and never cache replies for replay. Only hashes are stored. Each UTC hour allows ten rotations per account and ten recovery attempts per network.

## Sign-in for fixed accounts

POST /account/login takes an email and password and returns a session for one of the fixed demo accounts, which hold sample data. It is off unless `LOGIN_EMAILS` (comma-separated) and `LOGIN_PASSWORD_HASH` are set. Make the hash at a hidden prompt with `python -m api.login`; keep the password and the hash out of the repo, chat and logs. An account is made the first time its address signs in, and later sign-ins open the same data. There is no sign-up or password reset. All addresses share one password, so anyone who knows it can open all of them: use them for sample data only.

## Production limits

K_SERVICE or APP_ENV=production disables API docs and OpenAPI. On active instances successful requests schedule cleanup at most once per minute per process. A database advisory lock prevents overlapping batches. Each batch removes up to ten expired demos and clears up to ten replay audio payloads older than one day. Private accounts and replay text stay intact. Legacy replay rows age from migration. Idle instances run no timer. Cleanup transactions time out after five idle seconds. Each batch also removes up to 100 quota counters whose windows started over 48 hours ago. Spending records remain intact.

Speech attempts from one network can reserve at most one fifth of the daily global cap per IST day across accounts and demos. Failed attempts still count against that network. The global provider counter continues to settle actual charges. Shared networks share both allowances.

The API limits request bodies before parsing to 256 KiB, with 11 MiB allowed for voice, image and statement capture paths. The application logs generated request IDs and response status. Unexpected errors also log the HTTP method, route template, exception class and up to four application file and line locations. The handler omits exception messages, source text and request values. The hosting entry point disables Uvicorn access logs. Check infrastructure logging separately. Keep recovery codes, tokens and personal data out of URLs.

## Document uploads

Set `DOCUMENT_FINGERPRINT_KEY` to a stable random secret (for example `openssl rand -hex 32`) shared across all API instances and restarts. Without it, the server generates a per-process random key, so restarting or running multiple copies can read and charge the same receipt twice. `POST /captures/image` and `POST /captures/statement` require `sarvam_image` and `sarvam_statement` consent respectively (demos included), reserve page cost in the shared daily spend counter before calling the provider, and never store uploaded bytes, PDF passwords or raw OCR text.
