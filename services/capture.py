"""Capture and reconcile parsed events. The caller owns idempotency and locking."""

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from contracts.models import (
    CaptureManual,
    CaptureNotification,
    CaptureResult,
    Draft,
    DraftConfirm,
    DraftProposal,
    Evidence,
    Transaction,
    TransactionDetail,
    TransactionList,
)

from .state import Ledger, LedgerError


def _lookup(rows, identifier, version=None):
    row = next((r for r in rows if r.id == identifier), None)
    if row is None or getattr(row, "deleted_at", None):
        raise LedgerError("NOT_FOUND")
    if version is not None and row.version != version:
        raise LedgerError("VERSION_CONFLICT")
    return row


def _evidence(ledger, txn):
    return [e for e in ledger.evidence if e.transaction_id == txn.id]


def _result(cid, outcome, reason, now, txn=None, draft=None):
    return CaptureResult(
        capture_id=cid,
        outcome=outcome,
        reason=reason,
        transaction=txn,
        draft=draft,
        undo_until=now + timedelta(minutes=5) if txn else None,
    )


def _review(ledger, cid, alert, reason, candidate, now):
    missing = []
    if alert.amount_paise is None:
        missing.append("amount")
    if not alert.merchant_raw:
        missing.append("merchant")
    if candidate or reason == "possible_duplicate":
        missing.append("same_or_new")
    proposal = DraftProposal(
        txn_type=alert.txn_type,
        direction=alert.direction,
        amount_paise=alert.amount_paise,
        original_amount_minor=alert.original_amount_minor,
        original_currency=alert.original_currency,
        account_last4=alert.account_last4,
        merchant=alert.merchant_raw,
        category=None,
        essential=False,
        event_time=alert.event_time,
    )
    draft = Draft(
        id=uuid4(),
        version=1,
        proposed=proposal,
        missing=missing,
        reason=reason,
        possible_duplicate_of=candidate.id if candidate else None,
        status="open",
    )
    ledger.drafts.append(draft)
    ledger.draft_captures[draft.id] = cid
    return _result(cid, "review", "needs_review", now, draft=draft)


def _match(ledger, a):
    """Return candidate and, if an automatic match is unsafe, the review reason."""
    exact, nearby = [], []
    for t in ledger.transactions:
        if t.direction != a.direction and not (
            a.status == "reversed" and a.ref_id and t.ref_id == a.ref_id
        ):
            continue
        if t.account_last4 and a.account_last4 and t.account_last4 != a.account_last4:
            continue
        if t.ref_id and a.ref_id:
            if t.ref_id == a.ref_id:
                exact.append(t)
        elif (
            t.amount_paise == a.amount_paise
            and not (
                t.status in ("failed", "reversed")
                and a.status in ("pending", "success")
            )
            and abs(t.event_time - a.event_time) <= timedelta(minutes=2)
        ):
            nearby.append(t)

    candidates = exact or nearby
    if not candidates:
        return None, None
    t = candidates[0]
    if len(candidates) > 1:
        return t, "possible_duplicate"
    if t.deleted_at and not exact:
        return t, "possible_duplicate"
    if t.amount_paise != a.amount_paise or (
        t.txn_type != a.txn_type and a.status != "reversed"
    ):
        return t, "conflict"
    if exact:
        return t, None
    if not a.account_last4 or not t.account_last4:
        return t, "possible_duplicate"
    if (
        t.merchant
        and a.merchant_raw
        and t.merchant.strip().casefold() != a.merchant_raw.strip().casefold()
    ):
        return t, "conflict"
    sources = _evidence(ledger, t)
    if not sources or any(
        not e.source_app or e.source_app == a.source_app for e in sources
    ):
        return t, "possible_duplicate"
    for e in sources:
        old = ledger.alerts.get(e.capture_id)
        if (
            old
            and old.balance_paise is not None
            and a.balance_paise is not None
            and old.balance_paise != a.balance_paise
        ):
            return t, "conflict"
    return t, None


def _record(ledger, cid, fields, now, target=None, alert=None):
    source = "notification" if alert else "manual"
    ref = alert.ref_id if alert else None
    status = alert.status if alert else "success"
    txn = Transaction(
        id=uuid4(),
        version=1,
        evidence_count=1,
        is_demo=ledger.is_demo,
        deleted_at=None,
        source=source,
        ref_id=ref,
        status=status,
        account_last4=fields.pop("account_last4", None)
        or (alert.account_last4 if alert else None),
        confidence=alert.confidence if alert else 1.0,
        **fields,
    )
    ledger.originals[cid] = txn.model_copy()
    if target is None:
        outcome, reason = "created", "high_confidence" if alert else "user_entered"
        ledger.transactions.append(txn)
    else:
        # A failed attempt can precede a retry across a balance snapshot.
        # A late pending alert must not backdate the successful payment.
        if status == "success" and target.status in ("pending", "failed"):
            target.event_time = txn.event_time
        elif target.status != "success" or status != "pending":
            target.event_time = min(target.event_time, txn.event_time)
        target.account_last4 = target.account_last4 or txn.account_last4
        txn = target
        outcome = "merged"
        reason = "matched_ref" if ref and txn.ref_id == ref else "matched_without_ref"
        txn.ref_id = txn.ref_id or ref
        txn.version += 1
        txn.evidence_count += 1
        if status != txn.status and (
            txn.status == "pending"
            or (txn.status == "failed" and status == "success")
            or (txn.status == "success" and status == "reversed")
        ):
            txn.status = status
            outcome, reason = "updated", "status_change"
    ledger.evidence.append(
        Evidence(
            id=uuid4(),
            transaction_id=txn.id,
            capture_id=cid,
            source=source,
            source_app=alert.source_app if alert else None,
            ref_id=ref,
            event_time=fields["event_time"],
            confidence=alert.confidence if alert else 1.0,
        )
    )
    return _result(cid, outcome, reason, now, txn.model_copy())


def _ist_day(when):
    if when is None:
        return None
    if getattr(when, "tzinfo", None) is not None:
        return when.astimezone(timezone(timedelta(hours=5, minutes=30))).date()
    return when.date() if hasattr(when, "date") else None


def _shop_fit(left, right):
    a = (left or "").strip().casefold()
    b = (right or "").strip().casefold()
    if not a or not b:
        return True
    return a == b or a in b or b in a


def _manual_overlap(ledger, payload: CaptureManual):
    """Return (candidate txn or None, ask) when a typed payment may already exist."""
    day = _ist_day(payload.event_time)
    rows = []
    for t in ledger.transactions:
        rows.append(("saved", t, t.amount_paise, t.direction, t.merchant, t.txn_type, _ist_day(t.event_time), None if t.deleted_at else t.id))
    for d in ledger.drafts:
        if d.status != "open":
            continue
        p = d.proposed
        rows.append(("open", None, p.amount_paise, p.direction, p.merchant, p.txn_type, _ist_day(p.event_time), None))
    for kind, txn, amount, direction, merchant, txn_type, other_day, pay_id in rows:
        if amount != payload.amount_paise or direction != payload.direction or other_day is None or day is None:
            continue
        if txn_type in ("atm", "self_transfer", "card_bill", "wallet_topup") or payload.txn_type in (
            "atm", "self_transfer", "card_bill", "wallet_topup"
        ):
            if txn_type != payload.txn_type:
                continue
        gap = abs((day - other_day).days)
        same_day_fit = gap == 0 and _shop_fit(payload.merchant, merchant)
        nearby = 1 <= gap <= 3
        different_shop = gap == 0 and not _shop_fit(payload.merchant, merchant)
        if same_day_fit or nearby or different_shop:
            return txn if kind == "saved" and pay_id else None, True
    return None, False


def _review_manual(ledger, cid, payload, candidate, now):
    missing = ["same_or_new"]
    if not payload.merchant:
        missing.append("merchant")
    draft = Draft(
        id=uuid4(),
        version=1,
        proposed=DraftProposal(
            txn_type=payload.txn_type,
            direction=payload.direction,
            amount_paise=payload.amount_paise,
            original_amount_minor=None,
            original_currency=None,
            account_last4=payload.account_last4,
            merchant=payload.merchant,
            category=payload.category,
            essential=payload.essential,
            event_time=payload.event_time,
        ),
        missing=missing,
        reason="possible_duplicate",
        possible_duplicate_of=candidate.id if candidate else None,
        status="open",
    )
    ledger.drafts.append(draft)
    ledger.draft_captures[draft.id] = cid
    return _result(cid, "review", "needs_review", now, draft=draft)


def capture(
    ledger: Ledger,
    payload: CaptureManual | CaptureNotification,
    capture_id: UUID,
    now: datetime,
    *,
    trusted_balance=False,
) -> CaptureResult:
    if now.utcoffset() is None or (
        isinstance(payload, CaptureManual) and payload.event_time > now
    ):
        raise LedgerError()
    if isinstance(payload, CaptureManual):
        ledger.version += 1
        candidate, ask = _manual_overlap(ledger, payload)
        if ask:
            return _review_manual(ledger, capture_id, payload, candidate, now)
        return _record(ledger, capture_id, payload.model_dump(), now)
    # Compare original phone times, even if we clamp the posting time below.
    repeated = False
    for old in ledger.alerts.values():
        if (
            old.account_last4
            and payload.account_last4
            and old.account_last4 != payload.account_last4
        ):
            continue
        if old.ref_id and payload.ref_id and old.ref_id != payload.ref_id:
            continue
        # A terminal status may arrive first after the phone reconnects.
        if (
            payload.ref_id
            and payload.ref_id == old.ref_id
            and old.status in ("failed", "reversed")
            and (
                payload.status == "pending"
                or (old.status == "reversed" and payload.status == "success")
            )
            and old.confidence >= 0.9
            and old.amount_paise == payload.amount_paise
            and old.event_time >= payload.event_time
            and old.event_time <= now + timedelta(minutes=5)
        ):
            return _result(capture_id, "ignored", "not_a_payment", now)
        if old.fingerprint != payload.fingerprint or old.status != payload.status:
            continue
        if old.event_time == payload.event_time or (
            old.ref_id and old.ref_id == payload.ref_id
        ):
            return _result(capture_id, "ignored", "repost", now)
        repeated = True

    a = payload
    if now < a.event_time <= now + timedelta(minutes=5):
        a = a.model_copy(update={"event_time": now})
    target, reason = _match(ledger, a)
    if target and target.deleted_at and not reason:
        return _result(capture_id, "ignored", "repost", now)
    if repeated:
        reason = "possible_duplicate"
    if a.event_time > now:
        reason = "conflict"
    if a.status in ("failed", "reversed") and not target:
        if a.ref_id and a.confidence >= 0.9 and a.event_time <= now:
            ledger.alerts[capture_id] = payload
            ledger.version += 1
        return _result(capture_id, "ignored", "not_a_payment", now)
    if a.amount_paise is None:
        reason = "foreign_currency"
    elif a.confidence < 0.9 or a.txn_type == "unknown":
        reason = "low_confidence"
    elif target and not reason and {target.status, a.status} == {"failed", "success"}:
        # Use the status evidence, not the earliest timestamp on the merged row.
        previous = max(
            (
                old.event_time
                for e in _evidence(ledger, target)
                if (old := ledger.alerts.get(e.capture_id))
                and old.status == target.status
            ),
            default=target.event_time,
        )
        if a.status == "failed" and payload.event_time < previous:
            return _result(capture_id, "ignored", "not_a_payment", now)
        if a.status == "failed" or payload.event_time <= previous:
            reason = "conflict"
    ledger.alerts[capture_id] = payload
    ledger.version += 1
    if reason:
        return _review(ledger, capture_id, a, reason, target, now)
    fields = {
        "txn_type": a.txn_type,
        "direction": a.direction,
        "amount_paise": a.amount_paise,
        "merchant": a.merchant_raw,
        "category": None,
        "essential": False,
        "event_time": a.event_time,
    }
    result = _record(ledger, capture_id, fields, now, target, a)
    p = ledger.profile
    if (
        trusted_balance
        and a.source_kind == "bank_app"
        and a.account_last4
        and a.balance_paise is not None
        and a.balance_as_of
        and a.event_time <= a.balance_as_of <= now
        and (not p.balance_as_of or p.balance_as_of < a.balance_as_of)
    ):
        p.balance_paise, p.balance_as_of = a.balance_paise, a.balance_as_of
    return result


def undo(ledger, transaction_id, version, now):
    txn = _lookup(ledger.transactions, transaction_id, version)
    txn.deleted_at = now
    txn.version += 1
    ledger.version += 1
    return TransactionDetail(transaction=txn, evidence=_evidence(ledger, txn))


def split(ledger, transaction_id, version, now):
    txn = _lookup(ledger.transactions, transaction_id, version)
    events = _evidence(ledger, txn)
    if len(events) < 2 or any(e.capture_id not in ledger.originals for e in events):
        raise LedgerError()
    parts = [ledger.originals[e.capture_id].model_copy() for e in events]
    if any(t.status != txn.status for t in parts):
        raise LedgerError()  # a lifecycle update is not a separate payment
    parts[0].id, parts[0].version = txn.id, txn.version + 1
    ledger.transactions[ledger.transactions.index(txn)] = parts[0]
    ledger.transactions.extend(parts[1:])
    for e, part in zip(events, parts):
        e.transaction_id = part.id
    ledger.version += 1
    return TransactionList(items=parts)


def _open(ledger, draft_id, version):
    draft = _lookup(ledger.drafts, draft_id, version)
    if draft.status != "open":
        raise LedgerError("VERSION_CONFLICT")
    return draft


def reject(ledger, draft_id, version, now):
    draft = _open(ledger, draft_id, version)
    draft.status = "rejected"
    draft.version += 1
    ledger.version += 1


def confirm(ledger, draft_id, version, body: DraftConfirm, now):
    draft = _open(ledger, draft_id, version)
    cid = ledger.draft_captures[draft_id]
    a = ledger.alerts.get(cid)
    target = _lookup(ledger.transactions, body.merge_into) if body.merge_into else None
    if body.final.event_time > now or (
        a is not None and a.status in ("failed", "reversed") and not target
    ):
        raise LedgerError()
    if target and (
        target.amount_paise != body.final.amount_paise
        or target.direction != body.final.direction
        or (a is not None and target.ref_id and a.ref_id and target.ref_id != a.ref_id)
        or (
            a is not None
            and target.account_last4
            and a.account_last4
            and target.account_last4 != a.account_last4
        )
    ):
        raise LedgerError()
    result = _record(ledger, cid, body.final.model_dump(), now, target, a)
    draft.status = "confirmed"
    draft.version += 1
    ledger.version += 1
    return result
