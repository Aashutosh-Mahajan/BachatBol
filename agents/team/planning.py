"""Rules the coach team shares: which tools a question needs, and the reply code writes."""
from __future__ import annotations

import inspect
import json
import re
import unicodedata
from typing import Any, Callable, Optional, Union, get_args

from agents.graph.templates import render_sentence
from agents.sarvam import (
    RateLimitedError,
    SarvamTimeoutError,
    SpendCapExceededError,
)
from contracts.models import (
    AgentStep,
    Language,
)

from .state import ReducedReason
from .tools import (
    ALLOWED_TEAM_TOOLS,
    extract_price_from_question,
)

ROUTE_TOOLS = {
    "safe_to_spend": ("get_safe_to_spend",),
    "affordability": ("check_affordability",),
    "forecast": ("get_forecast",),
    "leaks": ("get_leaks",),
    "multi": ("get_forecast", "get_leaks"),
}
PRISM_ROUTES = list(ROUTE_TOOLS)
MAX_PLANNED_TOOL_CALLS = 4
MAX_REPLY_CHARS = 600
# Docs: on sarvam-105b, reasoning is on by default and counts toward max_tokens.
# A small budget can finish with length and empty content. 2048 is the documented
# default; reasoning_effort None turns thinking off for this short reply.
COACH_MAX_TOKENS = 2048
BACKUP_PLANNER_MAX_TOKENS = 256
PLANNER_DEADLINE_S = 8.0
MIN_BACKUP_BUDGET_S = 1.5

_ALLOWED_AGENT_ENGINES: frozenset[str] = frozenset(get_args(AgentStep.model_fields["engine"].annotation))


def validate_backup_model_in_contract(model_id: str) -> str:
    """Fail immediately if the configured backup model is missing from AgentStep.engine."""
    if model_id != "deepseekv4.1-flash-1214" or model_id not in _ALLOWED_AGENT_ENGINES:
        raise ValueError(
            f"Configured backup planner model '{model_id}' is not in AgentStep.engine contract: "
            f"{sorted(_ALLOWED_AGENT_ENGINES)}"
        )
    return model_id

_AGENT_FOR_TOOL: dict[str, str] = {
    "get_safe_to_spend": "buy_advisor",
    "check_affordability": "buy_advisor",
    "get_forecast": "forecaster",
    "get_leaks": "leak_detective",
}
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?।])\s+")


def _map_sarvam_error(exc: Exception) -> ReducedReason:
    if isinstance(exc, SpendCapExceededError):
        return "SPEND_CAP_REACHED"
    if isinstance(exc, RateLimitedError):
        return "RATE_LIMITED"
    if isinstance(exc, SarvamTimeoutError):
        return "TIMEOUT"
    return "SARVAM_UNAVAILABLE"


def _parse_tool_calls(response: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """Safely parse OpenAI-style tool_calls from Sarvam 105B, ignoring bad JSON/unknown tools."""
    choices = response.get("choices")
    if not isinstance(choices, list) or not choices:
        return []
    first = choices[0]
    message = first.get("message") if isinstance(first, dict) else None
    raw_calls = message.get("tool_calls") if isinstance(message, dict) else None
    if not isinstance(raw_calls, list):
        return []

    parsed: list[tuple[str, dict[str, Any]]] = []
    for entry in raw_calls[:MAX_PLANNED_TOOL_CALLS]:
        if not isinstance(entry, dict):
            continue
        fn = entry.get("function")
        if not isinstance(fn, dict):
            continue
        name = fn.get("name")
        if not isinstance(name, str) or name not in ALLOWED_TEAM_TOOLS:
            continue
        raw_args = fn.get("arguments", "{}")
        if isinstance(raw_args, dict):
            args = raw_args
        elif isinstance(raw_args, str):
            try:
                loaded = json.loads(raw_args)
            except ValueError:
                continue
            if not isinstance(loaded, dict):
                continue
            args = loaded
        else:
            continue
        parsed.append((name, args))
    return parsed


def _extract_chat_content(response: dict[str, Any]) -> Optional[str]:
    choices = response.get("choices")
    if not isinstance(choices, list) or not choices:
        return None
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str) and content.strip():
        return content.strip()
    return None


def _usable_coach_content(response: dict[str, Any]) -> Optional[str]:
    """Keep a finished coach sentence. Drop empty or cut-off replies."""
    choices = response.get("choices")
    if isinstance(choices, list) and choices and isinstance(choices[0], dict):
        if choices[0].get("finish_reason") == "length":
            return None
    return _extract_chat_content(response)


ConsentSource = Optional[Union[dict[str, bool], Callable[[], bool]]]


def _sarvam_text_consented(consent_flags: ConsentSource) -> bool:
    if consent_flags is None:
        return False
    if callable(consent_flags):
        try:
            return bool(consent_flags())
        except Exception:
            return False
    return bool(consent_flags.get("sarvam_text", False))


def _coach_chat_completion(sarvam: Any, messages: list[dict[str, Any]]) -> dict[str, Any]:
    """Ask 105B for one short coach sentence, with thinking off when the client supports it."""
    kwargs: dict[str, Any] = {"max_tokens": COACH_MAX_TOKENS}
    try:
        params = inspect.signature(sarvam.chat_completion).parameters
    except (TypeError, ValueError):
        params = {}
    if "reasoning_effort" in params or any(
        p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()
    ):
        # Docs: sarvam-105b turns thinking off with reasoning_effort null, not "none".
        kwargs["reasoning_effort"] = None
    return sarvam.chat_completion(messages, **kwargs)


_BUYING_QUESTION_RE = re.compile(
    r"\b(?:buy|purchase|afford|worth\s+buying|kharid|khareed|lun|lena|le\s+sakt[aei]|le\s+lun?)\b|खरीद|लूँ|लूं|लेना|ले\s+सक",
    re.IGNORECASE,
)
# The same words in the other languages. Endings vary, so only the start of each word is listed.
_BUYING_WORDS = (
    "வாங்க", "কিন", "কেনা", "కొన", "ಕೊಳ್ಳ", "ಖರೀದಿ", "ಕೊಂಡುಕೊ", "വാങ്ങ", "विकत", "घेऊ", "घ्याव",
    "ખરીદ", "લઈ શક", "ਖਰੀਦ", "ਖ਼ਰੀਦ", "ਲੈ ਸਕ", "କିଣ",
)
_FORECAST_WORDS = (
    "forecast", "next month", "30 day", "upcoming", "future", "पूर्वानुमान", "आगे",
    "அடுத்த மாத", "আগামী মাস", "পরের মাস", "వచ్చే నెల", "ಮುಂದಿನ ತಿಂಗಳ", "അടുത്ത മാസ",
    "पुढच्या महिन", "पुढील महिन", "આવતા મહિન", "ਅਗਲੇ ਮਹੀਨ", "ଆସନ୍ତା ମାସ",
)
_LEAK_WORDS = (
    "leak", "subscription", "autopay", "repeat", "fee", "रिसाव", "रिस रहा", "सब्सक्रिप्शन",
    "கசி", "சந்தா", "অপচয়", "সাবস্ক্রিপশন", "లీక్", "వృథా", "సబ్‌స్క్రిప్షన్", "ಸೋರಿಕೆ", "ಚಂದಾ", "ಪೋಲಾಗ",
    "ചോര", "ചോർ", "സബ്സ്ക്രിപ്ഷൻ", "गळती", "वाया", "सबस्क्रिप्शन", "લીક", "વેડફ", "સબ્સ્ક્રિપ્શન",
    "ਲੀਕ", "ਸਬਸਕ੍ਰਿਪਸ਼ਨ", "ଲିକ୍", "ସବସ୍କ୍ରିପସନ",
)


def _mentions(text: str, words: tuple[str, ...]) -> bool:
    plain = unicodedata.normalize("NFC", text)
    return any(unicodedata.normalize("NFC", word) in plain for word in words)


_BUYING_WITH_PRICE_RE = re.compile(
    r"\b(?:get|take|le\s+lu|le\s+lun|loon)\b|लूं",
    re.IGNORECASE,
)


def _keyword_fallback_tools(question: str, lang: Language = "en-IN") -> list[tuple[str, dict[str, Any]]]:
    lower = question.lower()
    planned: list[tuple[str, dict[str, Any]]] = []
    price = extract_price_from_question(question)
    is_buying = bool(_BUYING_QUESTION_RE.search(question)) or _mentions(lower, _BUYING_WORDS)
    is_buying_with_price = price is not None and (is_buying or bool(_BUYING_WITH_PRICE_RE.search(question)))
    if is_buying_with_price:
        planned.append(("check_affordability", {"item": render_sentence("spoken_item", lang)}))
    elif is_buying and price is None:
        return []
    if _mentions(lower, _FORECAST_WORDS):
        planned.append(("get_forecast", {}))
    if _mentions(lower, _LEAK_WORDS):
        planned.append(("get_leaks", {}))
    if not planned:
        planned.append(("get_safe_to_spend", {}))
    return planned


def _fit_whole_sentences(parts: list[str], max_chars: int = MAX_REPLY_CHARS) -> str:
    """Keep only whole sentences that fit within max_chars (never slice mid-amount)."""
    sentences: list[str] = []
    for part in parts:
        cleaned = (part or "").strip()
        if not cleaned:
            continue
        sentences.extend(s.strip() for s in _SENTENCE_SPLIT_RE.split(cleaned) if s.strip())

    kept: list[str] = []
    total = 0
    for sent in sentences:
        sep = 1 if kept else 0
        if total + sep + len(sent) > max_chars:
            break
        kept.append(sent)
        total += sep + len(sent)

    if kept:
        return " ".join(kept)
    # Single sentence over limit: safe fallback rather than slicing inside an amount
    return ""


def _build_code_reply(
    results: dict[str, Any],
    lang: Language,
    *,
    tool_failed: bool,
    missing_price: bool,
) -> str:
    parts: list[str] = []
    if "affordability" in results and results["affordability"] is not None:
        parts.append(results["affordability"].reply_text)
    if "safe_to_spend" in results and results["safe_to_spend"] is not None:
        parts.append(results["safe_to_spend"].message_text)
    if "forecast" in results and results["forecast"] is not None:
        parts.append(results["forecast"].message_text)
    if "leaks" in results and results["leaks"] is not None:
        leaks = results["leaks"]
        if leaks.items:
            parts.append(leaks.items[0].finding_text)
        else:
            parts.append(render_sentence("leaks_none", lang))
    if parts:
        fitted = _fit_whole_sentences(parts, MAX_REPLY_CHARS)
        if fitted:
            return fitted
    if missing_price:
        return render_sentence("please_clarify", lang)
    if tool_failed:
        return render_sentence("numbers_unavailable", lang)
    return render_sentence("please_clarify", lang)
