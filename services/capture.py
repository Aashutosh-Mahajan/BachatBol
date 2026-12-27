"""Capture and reconcile parsed events. The caller owns idempotency and locking."""

from datetime import datetime, timedelta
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

from .categories import category_for, remember
from .money import IST
from .same_payment import NEAR_DAYS, refs_rule_out, types_rule_out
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
        category=category_for(
            ledger, alert.merchant_raw, alert.txn_type, alert.direction
        ),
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
        txn.category = txn.category or fields.get("category")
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


def _day(when):
    return when.astimezone(IST).date()


def _alert_of(ledger, draft):
    return ledger.alerts.get(ledger.draft_captures.get(draft.id))


def _document(alert):
    """Which upload a record came from, or None when it was typed or a live alert."""
    if alert is None or not alert.source_app.startswith("doc."):
        return None
    return alert.fingerprint.rpartition(":")[0]


def _close(one, other, one_ref=None, other_ref=None):
    """Days between two records that could be one payment, or None."""
    if (
        one.amount_paise != other.amount_paise
        or one.direction != other.direction
        or one.event_time is None
        or other.event_time is None
        or types_rule_out(one.txn_type, other.txn_type)
        or refs_rule_out(one_ref, other_ref)
    ):
        return None
    gap = abs((_day(one.event_time) - _day(other.event_time)).days)
    return gap if gap <= NEAR_DAYS else None


def _document_twin(ledger, payload):
    """A payment known only from an uploaded document that this one may repeat.

    Payments that were typed or came as alerts are left alone: tea every day is
    several payments, not one.
    """
    ref = getattr(payload, "ref_id", None)
    found = []
    for t in ledger.transactions:
        if t.deleted_at or t.status not in ("success", "pending"):
            continue
        sources = _evidence(ledger, t)
        if not sources or not all(
            _document(ledger.alerts.get(e.capture_id)) for e in sources
        ):
            continue
        gap = _close(payload, t, ref, t.ref_id)
        if gap is not None:
            found.append((gap, t))
    return min(found, key=lambda pair: pair[0])[1] if found else None


def _ask_open_draft(ledger, txn, document=None, together=()):
    """A payment was just saved. If an open document row may be the same one, ask there.

    Rows of one document are separate payments, so they never question each other.
    Neither do drafts the person saves together.

    A waiting phone alert is asked about only when it carries the same bank reference:
    the UPI app's alert often waits here while the bank's alert is saved at once.
    """
    found = []
    for d in ledger.drafts:
        alert = _alert_of(ledger, d)
        source = _document(alert)
        if (
            alert is not None
            and source is None
            and d.status == "open"
            and d.id not in together
            and not d.possible_duplicate_of
            and d.reason in ("low_confidence", "possible_duplicate")
            and alert.ref_id
            and alert.ref_id == txn.ref_id
            and d.proposed.amount_paise == txn.amount_paise
            and d.proposed.direction == txn.direction
        ):
            _ask_same(d, txn)
            continue
        if (
            d.status != "open"
            or source is None
            or source == document
            or d.id in together
            or d.possible_duplicate_of
            or d.reason not in ("low_confidence", "possible_duplicate")
        ):
            continue
        gap = _close(d.proposed, txn, alert.ref_id, txn.ref_id)
        if gap is not None:
            found.append((gap, d))
    if not found:
        return
    _ask_same(min(found, key=lambda pair: pair[0])[1], txn)


def _ask_same(d, txn):
    d.reason = "possible_duplicate"
    d.possible_duplicate_of = txn.id
    if "same_or_new" not in d.missing:
        d.missing.append("same_or_new")
    d.version += 1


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
        possible_duplicate_of=candidate.id,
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
        chosen = payload.category is not None
        if not chosen:
            payload = payload.model_copy(update={"category": category_for(
                ledger, payload.merchant, payload.txn_type, payload.direction)})
        candidate = _document_twin(ledger, payload)
        if candidate:
            return _review_manual(ledger, capture_id, payload, candidate, now)
        result = _record(ledger, capture_id, payload.model_dump(), now)
        if chosen and payload.category != "other":  # older screens send "other" untouched
            remember(ledger, payload.merchant, payload.category, payload.txn_type)
        _ask_open_draft(ledger, result.transaction)
        return result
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
    if target is None and a.amount_paise is not None:
        target = _document_twin(ledger, a)
        reason = "possible_duplicate" if target else reason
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
        "category": category_for(ledger, a.merchant_raw, a.txn_type, a.direction),
        "essential": False,
        "event_time": a.event_time,
    }
    result = _record(ledger, capture_id, fields, now, target, a)
    if target is None:
        _ask_open_draft(ledger, result.transaction)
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


def edit(ledger, transaction_id, version, body: CaptureManual, now):
    """Save the person's correction. The alerts it came from stay as evidence."""
    txn = _lookup(ledger.transactions, transaction_id, version)
    if body.event_time > now:
        raise LedgerError()
    changed = body.category != txn.category
    for field, value in body.model_dump().items():
        setattr(txn, field, value)
    txn.version += 1
    ledger.version += 1
    if changed:
        remember(ledger, txn.merchant, txn.category, txn.txn_type)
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
        part.category = part.category or txn.category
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


def confirm(ledger, draft_id, version, body: DraftConfirm, now, together=()):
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
    if body.final.category != draft.proposed.category:
        remember(ledger, body.final.merchant, body.final.category, body.final.txn_type)
    draft.status = "confirmed"
    draft.version += 1
    if target is None:
        _ask_open_draft(ledger, result.transaction, _document(a), together)
    ledger.version += 1
    return result
