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
| POST /account | none | AccountSession (200, account_id UUID for Android ownerId only, token shown once, valid until recovery or deletion) |
| POST /account/recovery-code | private bearer, no body | RecoveryCode (200, shown once, replaces any previous code, 26 Crockford Base32 characters, ignores spaces, hyphens and case) |
| POST /account/recover | RecoveryCode as JSON, no bearer required | AccountSession (200, consumes the code and ends all previous sessions). Request a fresh code after recovery. |
| POST /account/login | LoginRequest as JSON, no bearer required | AccountSession (200, new token, other devices stay signed in). 401 for wrong details, 429 after ten tries an hour from one network, 404 when sign-in is switched off. |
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
| PUT /transactions/{id} | CaptureManual | TransactionDetail. A changed category is remembered for that shop. |
| DELETE /transactions/{id} | none | 204. The same alert again does not bring it back. |
| POST /transactions/{id}/undo | none | TransactionDetail, with `deleted_at` set |
| POST /transactions/{id}/split | none | TransactionList: the merged payment as separate ones |
| GET /drafts | | DraftList |
| POST /drafts/{id}/confirm | DraftConfirm | CaptureResult |
| POST /drafts/{id}/reject | none | 204 |
| GET /safe-to-spend?language= | | SafeToSpend |
| POST /affordability | AffordabilityRequest | AffordabilityResponse |
| POST /speech | SpeechRequest | SpeechResponse |
| GET /bills, GET /goals | | BillList, GoalList |
| POST /bills, POST /goals | BillInput, GoalInput | 201 Bill, Goal |
| PUT /bills/{id}, PUT /goals/{id} | BillInput, GoalInput | Bill, Goal |
| DELETE /bills/{id}, DELETE /goals/{id} | none | 204 |
| POST /bills/{id}/paid | BillPaid | Bill |
| GET /forecast?language= | | Forecast, without a purchase |
| POST /forecast | ForecastRequest | Forecast, with and without the purchase |
| GET /leaks?language= | | LeakList |
| GET /spending?language= | | Spending |
| GET /recap?language= | | Recap: the last seven days, today included |
| POST /recap/speech?language= | none | SpeechResponse. Speaks the lines of GET /recap. They hold no shop name. |
| GET /export | | AccountExport. Not stored by any cache. |
| POST /shops/suggestions | none | ShopSuggestionList. Sends shop names, never amounts, to Sarvam. Changes nothing. |
| POST /agents/ask | AgentAskRequest | `text/event-stream`: AgentStep, then one AgentAnswer |
| POST /agents/heard | multipart `file`, up to 30 s | HeardQuestion |
| POST /agents/answers/{answer_id}/reply | AgentReplyRequest | `text/event-stream`: AgentStep, then one AgentAnswer |
| POST /agents/answers/{answer_id}/speech | none | SpeechResponse |

Any error is an ErrorResponse; `HTTP_STATUS` in `models.py` maps codes to statuses.

## Rules

- Send the session as `Authorization: Bearer <token>`.
- Every POST except `/demo/session`, `/account`, `/account/recovery-code`, `/account/recover`, `/account/login` and `/forecast` carries an `Idempotency-Key` UUID. Same key and body: the saved result. Same key, other body: 409.
- Undo, split, confirm and reject send `If-Match: <version>`. An old version gets 409.
- PUT and DELETE on transactions, bills and goals, and POST /bills/{id}/paid, also send `If-Match: <version>`. PUT and DELETE need no `Idempotency-Key`.
- POST /forecast only reads, so it needs no `Idempotency-Key`. The purchase is in the body because addresses end up in server logs.
- A captured payment gets a category from the person's earlier choice for that shop, else from a known shop name, else null.
- Money is whole paise, times carry an offset, dates are IST. Null means unknown, never zero.
- A refund raises the balance. It lowers `spent_today_paise` only when linked to a payment made today.
- The same fingerprint again is `ignored` (repost). A different alert for the same payment is `merged`. A later failure or reversal is `updated`.
- In SafeToSpend, `pool` is F and `essentials_set_aside` is L from the plan. `shortfall_paise` is how far F is below zero; `essentials_shortfall_paise` is how far F is below L.
- POST /speech always returns 200. Without `sarvam_text` consent a real user gets `audio_error: CONSENT_REQUIRED` and nothing is sent; demo sessions need no consent. The spoken line uses `spoken_item` from `sentences.json` in place of a typed item name, unless the item is one of our samples. The name stays in `reply_text` on screen.

## Bills and goals

- A monthly bill keeps its original day: 31 January, 28 February, 31 March. Paying it adds the next month's bill once.
- A linked payment (`transaction_id`) is counted once, not as a bill and again as a spend. `paid: false` takes "paid" back.
- `set_aside_per_cycle_paise` lowers safe-to-spend until the goal is `done`. `saved_paise` is outside the balance and never changes it.

## Forecast, leaks and spending

- 30 days from today in IST, using the same rules as GET /safe-to-spend. Today's `safe_paise` equals `safe_today_paise`.
- `balance_paise` is the end of the day, after bills, income and daily essentials. `safe_paise` assumes nothing but essentials is spent before that day. On the day of the purchase it is what is left after it.
- Income counts only when `income_confirmed` is true, and `income_counted` says so. After payday the next one is taken to be a month later. When a day's safe amount cannot be known, it is null.
- A leak needs real payments as evidence. Rent, EMI, bills and yearly plans are never leaks. `total_yearly_paise` is the sum of the items.
- `runs_out_on` is the first day that ends below zero, in each series.
- All text with numbers comes from code, using `sentences.json`.

- Spending runs from the 1st to today in IST, against the 1st to the same day last month, or that month's last day if it is shorter.
- It counts successful and pending payments out, essentials included, as `spent_today_paise` does. Self-transfers, ATM, wallet top-ups, card bills and money received are not spending. A refund linked to a payment lowers that payment.
- A payment without a category is `other`. A category with nothing in one month shows 0 for it.

## Agent stream

```
event: step
data: {"type":"step","seq":1,"agent":"planner",...}

event: answer
data: {"type":"answer",...}
```

- Each `data` is one line of JSON. `seq` goes up by one per event; `started` and its end are two events. Lines starting with `:` keep the connection open.
- Send a step only when that work happens. Never invent, delay or replay steps for show.
- A problem before the stream starts is a normal ErrorResponse. After that the status is already 200, so the answer still comes, with `reduced_reason`. A stream that ends without an answer failed: offer to try again.
- The same `Idempotency-Key` and body gives the saved answer alone, with no steps and no model call.
- EventSource cannot send a token or a body. Use `fetch` and read the stream.
- Without `sarvam_text` consent, a private account gets the code answer with `CONSENT_REQUIRED`, and nothing is sent to Sarvam.
- POST /agents/heard needs `sarvam_voice` consent and returns the text only to the person who spoke. The text and the audio are not stored, so a used key is 409.
- An answer with `waiting_for: "price"` is a paused question. POST /agents/answers/{answer_id}/reply gives the price and returns a new answer, worked out on the account as it is then. A reply without one clear price is 422 and the question keeps waiting. It is 404 once answered, after 24 hours, or for another account.
- POST /agents/answers/{answer_id}/speech speaks the stored `reply_text`, in the language of the answer. `coach_text` is added only if it passed the checker and both fit in 600 characters. Consent, limits, the daily cap and the typed item name work as in POST /speech, and both share the same counters. Another account's answer is 404.
- The agents only read. A request to move money gets `refused`.

## Languages

`Language` has English and ten Indian languages. Odia is `od-IN` here and in Sarvam's speech, speech-to-text (REST) and translation APIs. Its realtime speech-to-text, Dictate, dubbing and document translation use `or-IN`: convert only in the Sarvam client. A code in the list does not mean the language is ready; see `reviewed_by` in `sentences.json`. `months` has month names for every language; day, month, year is the order in all of them.

`python -m contracts.languages` finds lost or changed fields, digits, wrong scripts and copied text. It cannot judge wording, so a fluent person reads every line before `reviewed_by` is filled in.
