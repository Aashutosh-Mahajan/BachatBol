"""LangGraph workflow for typed/spoken questions and coaching (read-only).

The main capture -> ledger -> safe-to-spend -> verdict flow does NOT depend on
this graph. Numeric verdict and safe-to-spend lines come directly from the
API's own `reply_text` / `message_text`; the LLM only provides optional
number-free advice that passes Stage 1 (EN) and Stage 2 (local) verification
or is dropped.
"""
from __future__ import annotations

from typing import Any, Optional

from langgraph.graph import END, START, StateGraph

from .state import CoachLLMClient, CoachState, Intent, ReadOnlyToolBackend, TraceEvent
from .templates import render_sentence
from .tools import ALLOWED_READ_ONLY_TOOLS, invoke_read_only_tool, is_money_move_request
from .verifier import (
    verify_coach_note_en,
    verify_coach_note_local,
    wrap_untrusted_data,
)

INTENT_OPTIONS: list[str] = ["safe_to_spend", "affordability", "recent_txns", "leaks"]
PRISM_CONFIDENCE_THRESHOLD = 0.75
MAX_COACH_ATTEMPTS = 2  # 1 initial try + 1 retry on Stage 1 failure


def _trace(node: str, engine: str, status: str, detail: str = "") -> list[TraceEvent]:
    return [{"node": node, "engine": engine, "status": status, "detail": detail}]


def build_coach_graph(
    *,
    tools: ReadOnlyToolBackend,
    llm: Optional[CoachLLMClient] = None,
):
    """Compile and return the BachatBol read-only coach StateGraph."""

    def router(state: CoachState) -> dict[str, Any]:
        user_text = state.get("user_text") or ""
        input_type = state.get("input_type") or "chat"
        consent = bool((state.get("consent_flags") or {}).get("sarvam_text", False))

        # Deterministic money-move refusal BEFORE any LLM call.
        if is_money_move_request(user_text):
            return {
                "intent": "move_money",
                "intent_confidence": 1.0,
                "trace": _trace("router", "code", "move_money_refused", "deterministic block"),
            }

        # Fast-path typed routes skip router LLM completely.
        if input_type in INTENT_OPTIONS:
            intent: Intent = input_type  # type: ignore[assignment]
            return {
                "intent": intent,
                "intent_confidence": 1.0,
                "trace": _trace("router", "code", "fast_path", intent),
            }

        # Free-text routing uses Prism only when consented and available.
        if llm is None or not consent or not user_text.strip():
            return {
                "intent": "clarify",
                "intent_confidence": 0.0,
                "trace": _trace("router", "code", "clarify", "no llm or consent"),
            }

        try:
            probs = llm.decide_intent(wrap_untrusted_data(user_text), INTENT_OPTIONS)
        except Exception as exc:
            return {
                "intent": "clarify",
                "intent_confidence": 0.0,
                "trace": _trace("router", "sarvam-prism", "error", type(exc).__name__),
            }

        if not isinstance(probs, dict):
            return {
                "intent": "clarify",
                "intent_confidence": 0.0,
                "trace": _trace("router", "sarvam-prism", "invalid_output", type(probs).__name__),
            }

        best_intent = "clarify"
        best_conf = 0.0
        for option in INTENT_OPTIONS:
            raw_score = probs.get(option, 0.0)
            try:
                score = float(raw_score)
            except (TypeError, ValueError):
                continue
            if score > best_conf:
                best_conf = score
                best_intent = option

        if best_conf < PRISM_CONFIDENCE_THRESHOLD:
            return {
                "intent": "clarify",
                "intent_confidence": best_conf,
                "trace": _trace("router", "sarvam-prism", "low_confidence", f"{best_intent}:{best_conf:.2f}"),
            }

        return {
            "intent": best_intent,  # type: ignore[typeddict-item]
            "intent_confidence": best_conf,
            "trace": _trace("router", "sarvam-prism", "routed", f"{best_intent}:{best_conf:.2f}"),
        }

    def route_after_router(state: CoachState) -> str:
        intent = state.get("intent", "clarify")
        if intent == "move_money":
            return "refuse_move_money"
        if intent == "clarify":
            return "clarify"
        return "run_tool"

    def refuse_move_money(state: CoachState) -> dict[str, Any]:
        lang = state.get("lang") or "en-IN"
        line = render_sentence("cannot_move_money", lang)
        return {
            "verdict_line_local": line,
            "coach_note_en": None,
            "coach_note_local": None,
            "verify_status": "fallback",
            "final_reply_local": line,
            "trace": _trace("refuse_move_money", "code", "refused", "zero write tools"),
        }

    def clarify(state: CoachState) -> dict[str, Any]:
        lang = state.get("lang") or "en-IN"
        line = render_sentence("please_clarify", lang)
        return {
            "verdict_line_local": line,
            "coach_note_en": None,
            "coach_note_local": None,
            "verify_status": "fallback",
            "final_reply_local": line,
            "trace": _trace("clarify", "code", "asked_clarify"),
        }

    def run_tool(state: CoachState) -> dict[str, Any]:
        intent = state.get("intent", "safe_to_spend")
        lang = state.get("lang") or "en-IN"
        user_id = state.get("user_id") or ""
        tool_map = {
            "safe_to_spend": "get_safe_to_spend",
            "affordability": "check_affordability",
            "recent_txns": "list_recent_txns",
            "leaks": "list_leaks",
        }
        tool_name = tool_map[intent]
        assert tool_name in ALLOWED_READ_ONLY_TOOLS

        price = state.get("price_paise")
        if tool_name == "check_affordability" and (price is None or price <= 0):
            line = render_sentence("please_clarify", lang)
            return {
                "tool_name": None,
                "tool_result": None,
                "solver_result": None,
                "verdict_line_local": line,
                "verify_status": "fallback",
                "trace": _trace("run_tool", "code", "invalid_price"),
            }

        try:
            result = invoke_read_only_tool(
                tools,
                tool_name,
                user_id=user_id,
                lang=lang,
                item=state.get("item") or "item",
                price_paise=price,
                essential=bool(state.get("essential", False)),
            )
        except ValueError as exc:
            return {
                "tool_name": None,
                "tool_result": None,
                "solver_result": None,
                "verdict_line_local": render_sentence("please_clarify", lang),
                "verify_status": "fallback",
                "trace": _trace("run_tool", "code", "value_error", str(exc)[:80]),
            }
        except Exception as exc:
            return {
                "tool_name": tool_name,
                "tool_result": None,
                "solver_result": None,
                "verdict_line_local": render_sentence("outage_ai", lang),
                "verify_status": "fallback",
                "trace": _trace("run_tool", "code", "tool_error", type(exc).__name__),
            }

        solver_result: Optional[dict[str, Any]] = None
        if tool_name == "check_affordability":
            solver_result = result
            # Use the API's authoritative reply_text verbatim (keeps caution & effect lines).
            line = result.get("reply_text") or render_sentence("please_clarify", lang)
        elif tool_name == "get_safe_to_spend":
            # Use the API's authoritative message_text verbatim.
            line = result.get("message_text") or render_sentence("outage_ai", lang)
        elif tool_name == "list_recent_txns":
            count = len(result.get("items") or [])
            line = (
                "आपके हाल के खर्च नीचे हैं।" if lang == "hi-IN" else "Here are your recent transactions."
            ) if count > 0 else (
                "अभी कोई खर्च दर्ज नहीं है।" if lang == "hi-IN" else "No recent transactions yet."
            )
        else:
            count = len(result.get("leaks") or [])
            line = (
                "यहाँ कुछ संभावित खर्च रिसाव मिले हैं।" if lang == "hi-IN" else "Here are potential recurring leaks."
            ) if count > 0 else (
                "अभी कोई बड़ा खर्च रिसाव नहीं मिला।" if lang == "hi-IN" else "No clear recurring leaks found right now."
            )

        return {
            "tool_name": tool_name,
            "tool_result": result,
            "solver_result": solver_result,
            "verdict_line_local": line,
            "coach_attempts": 0,
            "coach_rejection_reason": None,
            "trace": _trace("run_tool", "code", "ok", tool_name),
        }

    def coach(state: CoachState) -> dict[str, Any]:
        consent = bool((state.get("consent_flags") or {}).get("sarvam_text", False))
        solver_result = state.get("solver_result")
        attempts = int(state.get("coach_attempts") or 0) + 1

        if llm is None or not consent or solver_result is None:
            return {
                "coach_note_en": None,
                "coach_attempts": attempts,
                "verify_status": "fallback",
                "trace": _trace("coach", "code", "skipped", "no llm, consent, or verdict"),
            }

        verdict = str(solver_result.get("verdict") or "ASK")
        safe_context = wrap_untrusted_data(state.get("user_text") or state.get("item") or "")
        try:
            note = llm.generate_coach_note(
                verdict=verdict,
                context_data=safe_context,
                rejection_reason=state.get("coach_rejection_reason"),
            )
        except Exception as exc:
            return {
                "coach_note_en": None,
                "coach_attempts": attempts,
                "verify_status": "fallback",
                "trace": _trace("coach", "sarvam-105b", "error", type(exc).__name__),
            }

        return {
            "coach_note_en": note.strip() if isinstance(note, str) else None,
            "coach_attempts": attempts,
            "trace": _trace("coach", "sarvam-105b", "generated", f"attempt={attempts}"),
        }

    def verify_en(state: CoachState) -> dict[str, Any]:
        note = state.get("coach_note_en")
        solver_result = state.get("solver_result")
        attempts = int(state.get("coach_attempts") or 0)
        if not note:
            return {
                "coach_rejection_reason": None,
                "verify_status": "fallback",
                "trace": _trace("verify_en", "code", "dropped", "empty"),
            }
        verdict = str(solver_result.get("verdict")) if solver_result else None
        result = verify_coach_note_en(note, verdict)
        if result.ok:
            status = "retry_pass" if attempts > 1 else "pass"
            return {
                "coach_rejection_reason": None,
                "verify_status": status,
                "trace": _trace("verify_en", "code", status),
            }
        return {
            "coach_rejection_reason": result.reason,
            "verify_status": "fallback",
            "trace": _trace("verify_en", "code", "rejected", result.reason or "invalid"),
        }

    def route_after_verify_en(state: CoachState) -> str:
        note = state.get("coach_note_en")
        reason = state.get("coach_rejection_reason")
        attempts = int(state.get("coach_attempts") or 0)
        if not note:
            return "drop_coach"
        if reason is None:
            return "translate_coach"
        if attempts < MAX_COACH_ATTEMPTS and llm is not None:
            return "coach"
        return "drop_coach"

    def drop_coach(state: CoachState) -> dict[str, Any]:
        _ = state
        return {
            "coach_note_en": None,
            "coach_note_local": None,
            "verify_status": "fallback",
            "trace": _trace("drop_coach", "code", "dropped", "verdict line kept"),
        }

    def translate_coach(state: CoachState) -> dict[str, Any]:
        note_en = state.get("coach_note_en")
        lang = state.get("lang") or "en-IN"
        if not note_en:
            return {"coach_note_local": None, "trace": _trace("translate_coach", "code", "skipped")}
        if lang == "en-IN":
            return {
                "coach_note_local": note_en,
                "trace": _trace("translate_coach", "code", "passthrough_en"),
            }
        if llm is None:
            return {
                "coach_note_local": None,
                "verify_status": "fallback",
                "trace": _trace("translate_coach", "code", "no_llm"),
            }
        try:
            translated = llm.translate_text(note_en, "en-IN", lang)
        except Exception as exc:
            return {
                "coach_note_local": None,
                "verify_status": "fallback",
                "trace": _trace("translate_coach", "mayura:v1", "error", type(exc).__name__),
            }
        return {
            "coach_note_local": translated.strip() if isinstance(translated, str) else None,
            "trace": _trace("translate_coach", "mayura:v1", "translated", lang),
        }

    def verify_local(state: CoachState) -> dict[str, Any]:
        note_local = state.get("coach_note_local")
        lang = state.get("lang") or "en-IN"
        solver_result = state.get("solver_result")
        verdict = str(solver_result.get("verdict")) if solver_result else None
        if not note_local:
            return {
                "coach_note_local": None,
                "verify_status": "fallback",
                "trace": _trace("verify_local", "code", "dropped", "empty"),
            }
        result = verify_coach_note_local(note_local, lang, verdict)
        if result.ok:
            return {
                "trace": _trace("verify_local", "code", "pass"),
            }
        return {
            "coach_note_local": None,
            "verify_status": "fallback",
            "trace": _trace("verify_local", "code", "dropped", result.reason or "invalid"),
        }

    def finalize(state: CoachState) -> dict[str, Any]:
        verdict_line = state.get("verdict_line_local") or render_sentence(
            "please_clarify", state.get("lang") or "en-IN"
        )
        coach_local = state.get("coach_note_local")
        final = f"{verdict_line} {coach_local}".strip() if coach_local else verdict_line
        return {
            "final_reply_local": final,
            "trace": _trace("finalize", "code", "done", "with_coach" if coach_local else "verdict_only"),
        }

    graph = StateGraph(CoachState)
    graph.add_node("router", router)
    graph.add_node("refuse_move_money", refuse_move_money)
    graph.add_node("clarify", clarify)
    graph.add_node("run_tool", run_tool)
    graph.add_node("coach", coach)
    graph.add_node("verify_en", verify_en)
    graph.add_node("drop_coach", drop_coach)
    graph.add_node("translate_coach", translate_coach)
    graph.add_node("verify_local", verify_local)
    graph.add_node("finalize", finalize)

    graph.add_edge(START, "router")
    graph.add_conditional_edges(
        "router",
        route_after_router,
        {
            "refuse_move_money": "refuse_move_money",
            "clarify": "clarify",
            "run_tool": "run_tool",
        },
    )
    graph.add_edge("refuse_move_money", END)
    graph.add_edge("clarify", END)
    graph.add_edge("run_tool", "coach")
    graph.add_edge("coach", "verify_en")
    graph.add_conditional_edges(
        "verify_en",
        route_after_verify_en,
        {
            "coach": "coach",
            "translate_coach": "translate_coach",
            "drop_coach": "drop_coach",
        },
    )
    graph.add_edge("drop_coach", "finalize")
    graph.add_edge("translate_coach", "verify_local")
    graph.add_edge("verify_local", "finalize")
    graph.add_edge("finalize", END)

    return graph.compile()
