"""Read-only tool schemas for Sarvam 105B tool calling + strict dispatcher."""
from __future__ import annotations

from typing import Any, Optional

from contracts.models import Language

from .state import TeamBackend

ALLOWED_TEAM_TOOLS: frozenset[str] = frozenset({
    "get_safe_to_spend",
    "check_affordability",
    "get_forecast",
    "get_leaks",
})

# OpenAI-compatible tool definitions passed to Sarvam 105B (`POST /v2/chat/completions`).
READ_ONLY_TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_safe_to_spend",
            "description": "Read the user's safe-to-spend amount today and breakdown.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_affordability",
            "description": "Run the Buy or Wait solver for a specific purchase.",
            "parameters": {
                "type": "object",
                "properties": {
                    "item": {"type": "string", "minLength": 1, "maxLength": 120},
                    "price_paise": {"type": "integer", "minimum": 1},
                    "essential": {"type": "boolean"},
                },
                "required": ["item", "price_paise"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_forecast",
            "description": "Get the 30-day cash forecast, optionally comparing a planned purchase.",
            "parameters": {
                "type": "object",
                "properties": {
                    "item": {"type": "string", "minLength": 1, "maxLength": 120},
                    "price_paise": {"type": "integer", "minimum": 1},
                    "purchase_date": {"type": "string"},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_leaks",
            "description": "Find recurring money leaks backed by real payment evidence.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
]


def invoke_team_tool(
    backend: TeamBackend,
    tool_name: str,
    args: dict[str, Any],
    *,
    user_id: str,
    lang: Language,
) -> tuple[str, Any]:
    """Dispatch ONLY allowlisted read-only tools. Returns `(slot_name, result)`."""
    if tool_name not in ALLOWED_TEAM_TOOLS:
        raise PermissionError(f"Tool '{tool_name}' is not allowed")

    if tool_name == "get_safe_to_spend":
        return "safe_to_spend", backend.get_safe_to_spend(user_id, lang)

    if tool_name == "check_affordability":
        item = str(args.get("item") or "item").strip()[:120] or "item"
        raw_price = args.get("price_paise")
        if not isinstance(raw_price, int) or isinstance(raw_price, bool) or raw_price <= 0:
            raise ValueError("price_paise must be a positive integer")
        essential = bool(args.get("essential", False))
        return "affordability", backend.check_affordability(
            user_id,
            item=item,
            price_paise=raw_price,
            essential=essential,
            lang=lang,
        )

    if tool_name == "get_forecast":
        item_opt: Optional[str] = str(args["item"]).strip()[:120] if isinstance(args.get("item"), str) and args["item"].strip() else None
        raw_price = args.get("price_paise")
        price_opt = raw_price if isinstance(raw_price, int) and not isinstance(raw_price, bool) and raw_price > 0 else None
        date_opt = args.get("purchase_date") if isinstance(args.get("purchase_date"), str) else None
        return "forecast", backend.get_forecast(
            user_id,
            lang=lang,
            item=item_opt if price_opt else None,
            price_paise=price_opt if item_opt else None,
            purchase_date=date_opt if (item_opt and price_opt) else None,
        )

    return "leaks", backend.get_leaks(user_id, lang)
