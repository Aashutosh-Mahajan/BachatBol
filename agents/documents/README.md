# Document Processing (`agents/documents/`)

Plain-Python parsers and pre-extraction validators for receipts, UPI screenshots,
and bank statement PDFs read by Sarvam Document AI (`sarvam-vision-v1`).

- **Drafts only:** nothing is saved automatically; every item goes to Review.
- **No files or passwords retained.**
- **Keyed HMAC-SHA256 file fingerprint** rejects the same file twice before calling Document AI.
- **Overlap filter** skips rows matching already-captured alerts (by `ref_id` or `amount_paise + direction + date`).
- **Receipt math:** prefers Grand Total over Subtotal/Tax, warns and lowers confidence if `subtotal + tax != total`.

## Tests

```bash
python -m pytest agents/documents/tests -v
```
