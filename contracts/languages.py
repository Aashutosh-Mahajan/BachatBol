"""Checks that a translation is safe to use. A fluent person still has to read it.

python -m contracts.languages            check every language in sentences.json
python -m contracts.languages draft.json check one draft: {"language": "bn-IN", "lines": {key: text}}
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

FILE = Path(__file__).parent / "sentences.json"
SCRIPT = {
    "en-IN": "LATIN", "hi-IN": "DEVANAGARI", "mr-IN": "DEVANAGARI", "bn-IN": "BENGALI",
    "ta-IN": "TAMIL", "te-IN": "TELUGU", "kn-IN": "KANNADA", "ml-IN": "MALAYALAM",
    "gu-IN": "GUJARATI", "pa-IN": "GURMUKHI", "od-IN": "ORIYA",
}
JOINERS = "\u200c\u200d"  # needed inside some Indian words
MARKS = " .,;:!?'\"()-–’‘“”।"


def problems(language: str, lines: dict[str, str], sentences: dict[str, dict]) -> list[str]:
    """Everything code can see is wrong with these lines. An empty list is not proof of good wording."""
    found = [f"{key}: missing" for key in sentences if key not in lines]
    found += [f"{key}: unknown key" for key in lines if key not in sentences]
    for key, text in lines.items():
        if key not in sentences:
            continue
        entry = sentences[key]
        if not isinstance(text, str) or not text.strip() or text != text.strip():
            found.append(f"{key}: empty or has spaces around it")
            continue
        if sorted(re.findall(r"{([^{}]*)}", text)) != sorted(entry["fields"]):
            found.append(f"{key}: needs each of {sorted(entry['fields'])} exactly once")
        words = re.sub(r"{[^{}]*}", "", text)
        if any(c.isnumeric() for c in words) or "₹" in words:
            found.append(f"{key}: has a number or ₹; only fields may give amounts")
        strange = sorted({c for c in words if c not in MARKS and c not in JOINERS
                          and not c.isnumeric() and c != "₹"
                          and not unicodedata.name(c, "").startswith(SCRIPT[language] + " ")})
        if strange:
            found.append(f"{key}: unexpected characters {' '.join(strange)}")
        if len(text) > 300:
            found.append(f"{key}: too long")
        copied = [other for other in ("en-IN", "hi-IN") if other != language and text == entry[other]]
        if copied:
            found.append(f"{key}: same text as {copied[0]}")
    return found


def main() -> None:
    data = json.loads(FILE.read_text(encoding="utf-8"))
    sentences = data["sentences"]
    if len(sys.argv) > 1:
        draft = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
        found = problems(draft["language"], draft["lines"], sentences)
    else:
        found = [f"{language} {p}" for language in data["languages"]
                 for p in problems(language, {k: v[language] for k, v in sentences.items() if language in v}, sentences)]
    if found:
        sys.exit("\n".join(found))
    print("no problems found by code")


if __name__ == "__main__":
    main()
