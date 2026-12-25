# Spoken-Expense Parser (`agents/voice/`)

Plain-Python parser that converts a Saaras transcript (English, Hindi script,
or Hinglish/code-mixed) into zero or more `ParsedSpend` records using integer
paise. **No LLM does money math.**

```python
from agents.voice import ParsedSpend, parse_spoken_expenses

spends = parse_spoken_expenses("chai 30 and auto 90", language="en-IN")
```

## Covered Edge Cases (E3)

- Silence / empty / no amount → `[]`
- Hypothetical / planning questions (`"if I buy..."`, `"can I buy..."`, `"अगर मैं..."`) → `[]`
- Compound Hindi/Hinglish numbers (`dhai sau` → ₹250, `dedh sau` → ₹150, `saadhe teen sau` → ₹350, `sawa do sau` → ₹225, `paune do sau` → ₹175, `ढाई सौ`, `डेढ़ सौ`, `दो सौ पचास`, `तीन हज़ार`)
- Suffix multipliers (`1.5k`, `2k`, `1.25 lakh`), lakh commas (`1,25,000`), Indic digits across all 9 scripts
- Multiple spends in one sentence
- Self-corrections (`"no, 300 not 200"`, `"nahi 300"`, `"नहीं 300"`)
- Missing/ambiguous merchant → `merchant=None` with lower confidence (`<= 0.65`)

## Tests

```bash
python -m pytest agents/voice/tests -v
```
