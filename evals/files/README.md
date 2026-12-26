# BachatBol Document & Voice Eval Fixtures (`evals/files/`)

Strictly invented test set for receipts, statements, and voice prompts. **No real people, shops, accounts, or bank logos.**

## Contents

- `receipts/` — **10 PNG images**: clear grocery, clear pharmacy, clear cafe GST, blurred diner, tilted electronics, Hindi kirana, long 18-item supermarket, not-a-receipt landscape, not-a-receipt note, subtotal+tax mismatch.
- `statements/` — **6 PDF files**: 1 page, 3 pages, 8 pages, 9 pages, locked/encrypted (1 page), and two-column layout (1 page).
- `expected.json` — expected `amount_paise`, `event_time` date, outcome, and fake OCR text per file.
- `voice_lines.json` / `voice_lines.md` — **12 short spoken lines** (4 English, 4 Hindi, 4 Hinglish) for a human to record.
- `generate_fixtures.py` — deterministic generator that rebuilds all 16 files.
- `run_eval.py` — sends all 16 files through the FastAPI routes (`POST /captures/image`, `POST /captures/statement`) with a **fake reader by default**.

## Run (fake reader, zero Sarvam calls)

```bash
python evals/files/generate_fixtures.py
python evals/files/run_eval.py
```

Pass `--base-url http://localhost:8000` (with an existing session token if needed) to target a running API server.

## Estimated Real Sarvam Cost

Using `DOC_ESTIMATED_COST_PAISE_PER_PAGE = 50` (Rs 0.50/page, from `api/documents.py`):

- 10 receipt images × 1 page = 10 pages → **500 paise (Rs 5.00)**
- 5 unlocked statement PDFs (1 + 3 + 8 + 9 + 1) = 22 pages → **1,100 paise (Rs 11.00)**
- 1 locked statement PDF → rejected before provider call → **0 paise (Rs 0.00)**
- **Total estimated Document AI cost: 32 pages × 50 paise = 1,600 paise (Rs 16.00)**

`run_eval.py` **refuses** to make real Sarvam calls unless both `--real` and `--approve-real-sarvam` are explicitly passed with `SARVAM_API_KEY` set (after both people approve the budget).

## Known Note

`api/documents.py` uses `MAX_PDF_PAGES = 20` and a raw `/Type /Page` regex counter; all unlocked fixture PDFs here are standard uncompressed ReportLab PDFs with 1–9 pages.
