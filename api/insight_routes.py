"""Forecast, spending, leaks, weekly recap and export. Code does every calculation."""

from datetime import UTC, datetime

from fastapi import APIRouter, Request, Response

from contracts import models as m

from .planned import Planned
from .replay import once
from .routes import Key, Session
from .speech import say
from .store import Store

router = APIRouter()


@router.get("/forecast")
def forecast(t: Session, language: m.Language = "en-IN") -> m.Forecast:
    return Store(t).call("forecast", language=language, read_only=True)


@router.post("/forecast")
def forecast_purchase(t: Session, body: m.ForecastRequest) -> m.Forecast:
    return Store(t).call(
        "forecast", language=body.language, purchase=body.purchase, read_only=True
    )


@router.get("/spending")
def spending(t: Session, language: m.Language = "en-IN") -> m.Spending:
    return Store(t).call("spending", language=language, read_only=True)


@router.get("/leaks")
def leaks(t: Session, language: m.Language = "en-IN") -> m.LeakList:
    return Store(t).call("leaks", language=language, read_only=True)


@router.get("/recap")
def recap(t: Session, language: m.Language = "en-IN") -> m.Recap:
    return Store(t).call("recap", language=language, read_only=True)


@router.post("/recap/speech", response_model=m.SpeechResponse)
def recap_speech(request: Request, t: Session, key: Key, language: m.Language = "en-IN"):
    """Speaks our own lines. They hold no shop name and nothing the person typed."""

    def apply():
        text = " ".join(Store(t).call("recap", language=language, read_only=True).lines)
        return say(
            request, t, shown=text[:600], spoken=text, language=language, verify_status="pass"
        )

    return once(t, key, "recap/speech", language, apply)


@router.get("/export")
def export(t: Session, response: Response) -> m.AccountExport:
    response.headers["Cache-Control"] = "no-store"
    store = Store(t)
    planned = Planned(store)
    return m.AccountExport(
        exported_at=datetime.now(UTC),
        profile=store.profile(),
        transactions=store.transactions(),
        drafts=store.drafts().items,
        bills=planned.bills().items,
        goals=planned.goals().items,
    )
