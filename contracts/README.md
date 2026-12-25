# Contracts

`models.py` is the only source for every message between phone, web and server. Edit it, then regenerate. Never edit `generated/`.

Needs Python 3.12 and Node 22. From the repo root:

```bash
pip install -r contracts/requirements.txt
(cd contracts && npm ci)
python -m contracts.export          # rebuild schema.json and types.ts
python -m contracts.export --check  # fails if they are out of date
python -m pytest contracts
(cd contracts && npm test && npm run typecheck)
```

- `examples/valid/` holds `<Model>.<case>.json`. Use them as mock data. They are made up.
- `examples/invalid/` must be rejected by both Python and Ajv.
- `sentences.json` has every line that states a verdict or a number. Code fills the fields. A language ships only once `reviewed_by` names a fluent reader.
- `validate.mjs` gives Ajv validators, including the rule that `lines` add up.

## Endpoints

| Endpoint | Request | Response |
|---|---|---|
| POST /account | none | AccountSession (200, account_id UUID for Android ownerId only, token shown once, valid until deletion, cannot be recovered) |
| DELETE /account | bearer token only | 204, subsequent use returns 401 |
| POST /demo/session | none | DemoSession |
| GET, PUT /profile | Profile | Profile |
| POST /consents | ConsentRequest | 204 |
| POST /captures/notification | CaptureNotification | CaptureResult |
| POST /captures/manual | CaptureManual | CaptureResult |
| POST /captures/voice, /captures/image | file and `meta` (CaptureVoiceMeta, CaptureImageMeta) | 202 CaptureStatus |
| GET /captures/{id} | | CaptureStatus |
| GET /transactions | | TransactionList |
| GET /transactions/{id} | | TransactionDetail |
| POST /transactions/{id}/undo | none | TransactionDetail, with `deleted_at` set |
| POST /transactions/{id}/split | none | TransactionList: the merged payment as separate ones |
| GET /drafts | | DraftList |
| POST /drafts/{id}/confirm | DraftConfirm | CaptureResult |
| POST /drafts/{id}/reject | none | 204 |
| GET /safe-to-spend?language= | | SafeToSpend |
| POST /affordability | AffordabilityRequest | AffordabilityResponse |
| POST /speech | SpeechRequest | SpeechResponse |

Any error is an ErrorResponse; `HTTP_STATUS` in `models.py` maps codes to statuses.

## Rules

- Send the session as `Authorization: Bearer <token>`.
- Every POST except `/demo/session` and `/account` carries an `Idempotency-Key` UUID. Same key and body: the saved result. Same key, other body: 409.
- Undo, split, confirm and reject send `If-Match: <version>`. An old version gets 409.
- Money is whole paise, times carry an offset, dates are IST. Null means unknown, never zero.
- A refund raises the balance. It lowers `spent_today_paise` only when linked to a payment made today.
- The same fingerprint again is `ignored` (repost). A different alert for the same payment is `merged`. A later failure or reversal is `updated`.
- In SafeToSpend, `pool` is F and `essentials_set_aside` is L from the plan. `shortfall_paise` is how far F is below zero; `essentials_shortfall_paise` is how far F is below L.
- POST /speech always returns 200. Without `sarvam_text` consent a real user gets `audio_error: CONSENT_REQUIRED` and nothing is sent; demo sessions need no consent. The spoken line uses `spoken_item` from `sentences.json` in place of a typed item name, unless the item is one of our samples. The name stays in `reply_text` on screen.
