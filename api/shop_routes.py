"""POST /shops/suggestions: categories to check for payments that have none. It changes nothing."""

from fastapi import APIRouter, Request

import services
from agents.sarvam import SarvamError
from agents.shops import MAX_SHOPS, may_send, suggest_categories
from contracts import models as m
from services.categories import shop_key

from .agent_routes import _model_client
from .db import set_owner
from .errors import ApiError
from .replay import once
from .routes import Key, Session
from .store import Store

shop_router = APIRouter()


def _snapshot(settings, tenant):
    """Read in its own short transaction, so no account stays locked while Sarvam answers."""
    with settings.connect() as db:
        set_owner(db, tenant.user_id)
        allowed = db.execute(
            # Demos need it too: a visitor can type anything as a shop name.
            """SELECT EXISTS(SELECT 1 FROM consents WHERE user_id=%s
            AND purpose='sarvam_text' AND revoked_at IS NULL)""",
            (tenant.user_id,),
        ).fetchone()[0]
        own = type(tenant)(db=db, user_id=tenant.user_id)
        return allowed, services.Ledger.model_validate(Store(own).load())


def _shops(ledger):
    """Unmarked shops, the newest first, and the names of the shops the person marked."""
    unmarked, known = {}, {}
    for t in sorted(ledger.transactions, key=lambda t: t.event_time, reverse=True):
        key = shop_key(t.merchant)
        if not key or getattr(t, "deleted_at", None) or t.direction != "debit" or t.txn_type != "spend" or t.status != "success":
            continue
        if key in ledger.shop_categories:
            known.setdefault(t.merchant, ledger.shop_categories[key])
        elif t.category is None and may_send(t.merchant):
            unmarked.setdefault(key, []).append(t)
    return list(unmarked.values())[:MAX_SHOPS], known


@shop_router.post("/shops/suggestions", response_model=m.ShopSuggestionList)
def suggestions(request: Request, t: Session, key: Key):
    settings = request.app.state.settings

    def apply():
        allowed, ledger = _snapshot(settings, t)
        if not allowed:
            raise ApiError(403, "CONSENT_REQUIRED", "Allow sending shop names to Sarvam first",
                           details={"purpose": "sarvam_text"})
        shops, known = _shops(ledger)
        if not shops:
            return m.ShopSuggestionList(items=[])
        client, reason = _model_client(request, t, True)
        if reason == "RATE_LIMITED":
            raise ApiError(429, "RATE_LIMITED", "Too many requests. Try again later.", retry_after=60)
        if client is None:
            raise ApiError(503, "SARVAM_UNAVAILABLE", "Suggestions are unavailable. You can choose a category yourself.")
        by_name = {payments[0].merchant: payments for payments in shops}
        try:
            with client:
                found = suggest_categories(client, list(by_name), known)
        except SarvamError:
            raise ApiError(
                503, "SARVAM_UNAVAILABLE", "Suggestions are unavailable. You can choose a category yourself."
            ) from None
        return m.ShopSuggestionList(items=[
            m.ShopSuggestion(
                transaction=m.Transaction.model_validate(by_name[name][0].model_dump()),
                payments=len(by_name[name]), category=category, similar_to=similar,
            )
            for name, category, similar in found
        ])

    return once(t, key, "shops/suggestions", None, apply)
