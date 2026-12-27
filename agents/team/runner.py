"""Run the coach graph and turn its work into contract-validated SSE events.

`AgentStep` events are numbered here, in the order the work really happened, followed by
exactly one `AgentAnswer`. See graph.py for the agents.
"""
from __future__ import annotations

import time  # noqa: F401  (tests move this clock)
from typing import Any, Iterator, Optional
from uuid import UUID, uuid4

from langgraph.types import Command

from agents.graph.templates import render_sentence
from agents.sarvam import SarvamClient
from contracts.models import AgentAnswer, AgentStep, Language

from .graph import TeamRun, team_graph
from .planning import (  # noqa: F401  (used by the API, the model check and tests)
    PRISM_ROUTES,
    ConsentSource,
    _build_code_reply,
    _fit_whole_sentences,
    _parse_tool_calls,
)
from .state import TeamBackend


def format_sse(event: AgentStep | AgentAnswer) -> str:
    """Serialize an AgentStep or AgentAnswer as a single SSE frame."""
    return f"event: {event.type}\ndata: {event.model_dump_json()}\n\n"


def run_agent_team(
    *,
    user_id: str,
    question: str,
    language: Language,
    backend: TeamBackend,
    sarvam: Optional[SarvamClient] = None,
    consent_flags: ConsentSource = None,
    answer_id: Optional[UUID] = None,
    checkpointer: Any = None,
    thread_id: Optional[str] = None,
    price_paise: Optional[int] = None,
) -> Iterator[AgentStep | AgentAnswer]:
    """Stream real AgentStep events followed by exactly one AgentAnswer.

    With a checkpointer, a purchase without a price pauses the graph and the answer asks for
    it. Calling again with the same thread_id and price_paise carries on from there.
    """
    run = TeamRun(
        user_id=user_id,
        question=question,
        backend=backend,
        sarvam=sarvam,
        consent_flags=consent_flags,
        answer_id=answer_id or uuid4(),
        can_pause=checkpointer is not None,
    )
    start = {"language": language} if price_paise is None else Command(resume=price_paise)
    config: dict[str, Any] = {}
    options: dict[str, Any] = {}
    if checkpointer is not None:
        config = {"configurable": {"thread_id": thread_id}}
        # Written once, when the graph stops: a finished answer needs no history.
        options = {"durability": "exit"}
    seq = 0
    paused = False
    for mode, chunk in team_graph(checkpointer).stream(
        start, config, context=run, stream_mode=["custom", "updates"], **options
    ):
        if mode == "updates":
            paused = paused or "__interrupt__" in chunk
        elif isinstance(chunk, AgentAnswer):
            yield chunk
        else:
            seq += 1
            yield AgentStep(type="step", seq=seq, **chunk)
    if paused:
        yield AgentAnswer(
            type="answer",
            answer_id=run.answer_id,
            kind="clarify",
            language=language,
            reply_text=render_sentence("ask_price", language),
            coach_text=None,
            verify_status="fallback",
            reduced_reason=None,
            safe_to_spend=None,
            affordability=None,
            forecast=None,
            leaks=None,
            waiting_for="price",
        )
