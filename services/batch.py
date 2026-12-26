"""Save several Review drafts in one step: all of them, or none."""

from contracts.models import CaptureManual, DraftConfirm

from .capture import _open, confirm
from .state import LedgerError


def confirm_many(ledger, refs, now):
    """Save drafts as proposed. A draft that still needs an answer is refused.

    Every draft is checked before the first one is saved, so an error changes nothing.
    """
    if len({ref.id for ref in refs}) != len(refs):
        raise LedgerError()
    ready = []
    for ref in refs:
        draft = _open(ledger, ref.id, ref.version)
        p = draft.proposed
        if (
            draft.reason != "low_confidence"
            or draft.missing
            or draft.possible_duplicate_of
            or p.txn_type == "unknown"
            or p.amount_paise is None
            or p.event_time is None
            or p.event_time > now
        ):
            raise LedgerError()
        alert = ledger.alerts.get(ledger.draft_captures[ref.id])
        if alert is not None and alert.status in ("failed", "reversed"):
            raise LedgerError()
        final = CaptureManual(
            **p.model_dump(exclude={"original_amount_minor", "original_currency"})
        )
        ready.append((ref, DraftConfirm(final=final, merge_into=None)))
    together = {ref.id for ref in refs}
    return [
        confirm(ledger, ref.id, ref.version, body, now, together) for ref, body in ready
    ]
