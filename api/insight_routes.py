"""Forecast, spending and leaks. Read-only: code does every calculation, no model is called."""

from fastapi import APIRouter

from contracts import models as m

from .routes import Session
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
