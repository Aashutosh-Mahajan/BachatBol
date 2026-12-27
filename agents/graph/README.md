# Coach Graph & Two-Stage Verifier (`agents/graph/`)

Shared parts of the coach: prewritten lines, the refusal of money moves, the read-only tools and the verifier.
The LangGraph graph that uses them is `agents/team/graph.py`.
The main flow (capture → ledger → safe-to-spend → Buy or Wait verdict) does
**not** depend on this package.

## Design Rules (plan §4 + memory #289)

1. **Verdict lines are prewritten sentences** loaded from `contracts/sentences.json`
   and filled in by Python. They are never generated or translated by an LLM.
2. **Optional AI advice (`coach_note`) contains zero numbers, dates, amounts,
   percentages, currency markers, `{placeholders}`, or verdict contradictions.**
   Checked twice: Stage 1 (English, pre-translation) and Stage 2 (localized,
   post-translation, before TTS). Any failure drops the coach note (`verify_status="fallback"`)
   while the prewritten verdict line always ships.
3. **Read-only tools only:** `get_safe_to_spend`, `check_affordability`,
   `list_recent_txns`, `list_leaks`. Requests to move/send/pay money are refused
   deterministically before any LLM call.
4. **Prompt injection safety:** Untrusted text is wrapped in `<data>...</data>`
   with inner tags escaped. No write tools exist.
5. **Consent gate:** Without `sarvam_text` consent, zero Sarvam LLM or
   translation calls leave the graph.

## Tests

No real Sarvam calls are made. Run from repo root with Python 3.12:

```bash
python -m pytest agents/tests -v
```
