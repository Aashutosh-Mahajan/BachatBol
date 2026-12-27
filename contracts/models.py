"""Shared formats for BachatBol. This file is the only source.

JSON Schema and TypeScript types in contracts/generated/ are built from it
with `python -m contracts.export`. Money is whole paise (int). Times carry an
offset. Unknown fields are rejected. None means unknown, never zero.
"""
from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal, Optional
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, SecretStr, model_validator

MAX_PAISE = 2**53 - 1  # largest integer JavaScript reads exactly

Paise = Annotated[int, Field(strict=True, ge=-MAX_PAISE, le=MAX_PAISE)]
PositivePaise = Annotated[int, Field(strict=True, gt=0, le=MAX_PAISE)]
NonNegativePaise = Annotated[int, Field(strict=True, ge=0, le=MAX_PAISE)]
Count = Annotated[int, Field(strict=True, ge=0)]
Confidence = Annotated[float, Field(ge=0, le=1)]
Last4 = Annotated[str, Field(pattern=r"^[0-9]{4}$")]
CurrencyCode = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
ShortText = Annotated[str, Field(min_length=1, max_length=200)]

Language = Literal[
    "en-IN", "hi-IN", "bn-IN", "ta-IN", "te-IN", "kn-IN",
    "ml-IN", "mr-IN", "gu-IN", "pa-IN", "od-IN",
]
TxnType = Literal[
    "spend", "refund", "cashback", "income", "self_transfer", "atm",
    "wallet_topup", "card_bill", "emi", "lending", "unknown",
]
Direction = Literal["debit", "credit"]
TxnStatus = Literal["success", "pending", "failed", "reversed"]
Category = Literal[
    "food", "groceries", "travel", "bills", "rent", "shopping", "health",
    "education", "entertainment", "transfer", "other",
]
Source = Literal["notification", "manual", "voice", "image", "statement"]
MissingField = Literal["balance", "fresh_balance", "next_income_date"]
VerifyStatus = Literal["pass", "retry_pass", "fallback"]


def _when(field: str, values: list[str], then: dict[str, Any], otherwise: dict[str, Any]) -> dict[str, Any]:
    """JSON Schema if/then/else, so JavaScript enforces the same rule as Python."""
    return {
        "if": {"properties": {field: {"enum": values}}},
        "then": {"properties": then},
        "else": {"properties": otherwise},
    }


NULL = {"type": "null"}
NOT_NULL = {"not": {"type": "null"}}
EMPTY = {"maxItems": 0}
NOT_EMPTY = {"minItems": 1}


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------- session, profile, consent ----------

class DemoSession(Model):
    token: str
    expires_at: AwareDatetime
    is_demo: Literal[True]


class RecoveryCode(Model):
    recovery_code: str = Field(pattern=r"^[- ]*([0-9A-HJKMNP-TV-Za-hjkmnp-tv-z][- ]*){26}$", min_length=26, max_length=64, repr=False)


class LoginRequest(Model):
    email: str = Field(min_length=3, max_length=254)
    password: SecretStr = Field(min_length=1, max_length=128)


class AccountSession(Model):
    account_id: UUID
    token: str = Field(min_length=43)
    is_demo: Literal[False]
    warning: str = Field(min_length=1)


class Profile(Model):
    """What the user tells us. next_income_paise is an estimate, never cash in hand."""
    language: Language
    balance_paise: Optional[Paise]
    balance_as_of: Optional[AwareDatetime]
    next_income_date: Optional[date]
    next_income_paise: Optional[PositivePaise]
    income_confirmed: bool
    buffer_paise: NonNegativePaise
    daily_essentials_paise: Optional[NonNegativePaise]


class ConsentRequest(Model):
    purpose: Literal[
        "notification_capture", "sarvam_voice", "sarvam_image",
        "sarvam_statement", "sarvam_text", "sarvam_own_voice",
    ]
    granted: bool
    policy_version: str
    language: Language


# ---------- captures ----------

class CaptureNotification(Model):
    """Fields parsed on the phone. Raw or masked text is never uploaded."""
    model_config = ConfigDict(extra="forbid", json_schema_extra={
        "if": {"properties": {"original_currency": {"type": "null"}}},
        "then": {"properties": {"amount_paise": NOT_NULL, "original_amount_minor": NULL}},
        "else": {"properties": {"amount_paise": NULL, "original_amount_minor": NOT_NULL}},
    })
    device_id: UUID
    source_app: ShortText
    source_kind: Literal["upi_app", "bank_app", "sms_app"]
    sender: Optional[ShortText]
    txn_type: TxnType
    direction: Direction
    status: TxnStatus
    amount_paise: Optional[PositivePaise]
    currency: Literal["INR"]
    original_amount_minor: Optional[PositivePaise]
    original_currency: Optional[CurrencyCode]
    merchant_raw: Optional[ShortText]
    ref_id: Optional[ShortText]
    account_last4: Optional[Last4]
    balance_paise: Optional[Paise]
    balance_as_of: Optional[AwareDatetime]
    event_time: AwareDatetime
    posted_at: AwareDatetime
    fingerprint: ShortText
    parser_version: ShortText
    confidence: Confidence

    @model_validator(mode="after")
    def _currency(self) -> CaptureNotification:
        foreign = self.original_currency is not None
        if (self.amount_paise is None) != foreign or (self.original_amount_minor is not None) != foreign:
            raise ValueError("use amount_paise for rupees, or original_* for foreign currency")
        return self


class CaptureManual(Model):
    txn_type: TxnType
    direction: Direction
    amount_paise: PositivePaise
    merchant: Optional[ShortText]
    category: Optional[Category]
    essential: bool
    account_last4: Optional[Last4]
    event_time: AwareDatetime


class CaptureVoiceMeta(Model):
    duration_ms: Annotated[int, Field(strict=True, gt=0, le=30000)]
    language_hint: Optional[Language]
    intent_hint: Literal["expense", "question"]
    recorded_at: AwareDatetime


class CaptureImageMeta(Model):
    kind: Literal["receipt", "screenshot"]
    taken_at: Optional[AwareDatetime]


class Transaction(Model):
    id: UUID
    version: Count
    txn_type: TxnType
    direction: Direction
    status: TxnStatus
    amount_paise: PositivePaise
    merchant: Optional[ShortText]
    category: Optional[Category]
    essential: bool
    ref_id: Optional[ShortText]
    account_last4: Optional[Last4]
    event_time: AwareDatetime
    source: Source
    confidence: Confidence
    evidence_count: Annotated[int, Field(strict=True, ge=1)]
    is_demo: bool
    deleted_at: Optional[AwareDatetime]


class Evidence(Model):
    id: UUID
    transaction_id: UUID
    capture_id: UUID
    source: Source
    source_app: Optional[ShortText]
    ref_id: Optional[ShortText]
    event_time: AwareDatetime
    confidence: Confidence


class TransactionDetail(Model):
    transaction: Transaction
    evidence: list[Evidence]


class TransactionList(Model):
    """GET /transactions, and the result of splitting a merged payment."""
    items: list[Transaction]


class DraftProposal(Model):
    txn_type: TxnType
    direction: Direction
    amount_paise: Optional[PositivePaise]
    original_amount_minor: Optional[PositivePaise]
    original_currency: Optional[CurrencyCode]
    merchant: Optional[ShortText]
    category: Optional[Category]
    essential: bool
    account_last4: Optional[Last4]
    event_time: Optional[AwareDatetime]


class Draft(Model):
    id: UUID
    version: Count
    proposed: DraftProposal
    missing: list[Literal["amount", "merchant", "event_time", "same_or_new"]]
    reason: Literal[
        "low_confidence", "possible_duplicate", "conflict",
        "foreign_currency", "missing_field", "untrusted_sender",
    ]
    possible_duplicate_of: Optional[UUID]
    status: Literal["open", "confirmed", "rejected"]


class DraftList(Model):
    items: list[Draft]


class DraftConfirm(Model):
    """The user's final values. merge_into is set when they say it is the same payment."""
    final: CaptureManual
    merge_into: Optional[UUID]


_RESULT_RULES = {"allOf": [
    _when("outcome", ["created", "merged", "updated"], {"transaction": NOT_NULL}, {"transaction": NULL}),
    _when("outcome", ["review"], {"draft": NOT_NULL}, {"draft": NULL}),
]}


class CaptureResult(Model):
    """updated: a later alert changed the status of a payment we already have."""
    model_config = ConfigDict(extra="forbid", json_schema_extra=_RESULT_RULES)
    capture_id: UUID
    outcome: Literal["processing", "created", "merged", "updated", "review", "ignored", "failed"]
    reason: Literal[
        "high_confidence", "matched_ref", "matched_without_ref", "repost",
        "status_change", "user_entered", "needs_review", "not_a_payment",
        "job_running", "unreadable",
    ]
    transaction: Optional[Transaction]
    draft: Optional[Draft]
    undo_until: Optional[AwareDatetime]

    @model_validator(mode="after")
    def _shape(self) -> CaptureResult:
        if (self.transaction is not None) != (self.outcome in ("created", "merged", "updated")):
            raise ValueError("transaction is set only for created, merged and updated")
        if (self.draft is not None) != (self.outcome == "review"):
            raise ValueError("draft is set only for review")
        return self


class StatementSuggestion(Model):
    """Something seen in a statement. The person confirms it before it is used."""
    label: ShortText
    amount_paise: PositivePaise
    day_of_month: Annotated[int, Field(strict=True, ge=1, le=31)]
    seen: Annotated[int, Field(strict=True, ge=1)]


class StatementSummary(Model):
    """What one bank statement held. The three payment counts are for this upload only."""
    from_day: Optional[date]
    to_day: Optional[date]
    rows_read: Count
    already_saved: Count
    to_add: Count
    to_check: Count
    unclear: Count
    closing_balance_paise: Optional[Paise]
    income: list[StatementSuggestion]
    bills: list[StatementSuggestion]


class CaptureStatus(Model):
    """GET /captures/{id}. Voice, image and statement captures can hold several payments."""
    capture_id: UUID
    state: Literal["processing", "done", "failed"]
    results: list[CaptureResult]
    statement: Optional[StatementSummary] = None


class DraftRef(Model):
    id: UUID
    version: Annotated[int, Field(strict=True, ge=1)]


class DraftConfirmMany(Model):
    """Save drafts exactly as shown. All of them are saved, or none."""
    drafts: Annotated[list[DraftRef], Field(min_length=1, max_length=500)]


class CaptureResultList(Model):
    results: list[CaptureResult]


class StatementNext(Model):
    """GET /statements/next. month is YYYY-MM, the month a statement is still missing for."""
    model_config = ConfigDict(extra="forbid", json_schema_extra=_when(
        "ask", [True], {"month": NOT_NULL, "reason": NOT_NULL}, {"month": NULL, "reason": NULL}))
    ask: bool
    month: Optional[Annotated[str, Field(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")]]
    reason: Optional[Literal["setup", "monthly"]]

    @model_validator(mode="after")
    def _shape(self) -> StatementNext:
        if (self.month is not None) != self.ask or (self.reason is not None) != self.ask:
            raise ValueError("month and reason go with ask only")
        return self


# ---------- money answers ----------

class Line(Model):
    key: Literal[
        "balance", "bills_due", "goal_set_aside", "buffer", "unreflected_pending",
        "pool", "essentials", "safe_today", "essential_limit", "price",
    ]
    amount_paise: Paise


_SAFE_NUMBERS = ("safe_today_paise", "pool_paise", "shortfall_paise", "spent_today_paise", "days_left")


class SafeToSpend(Model):
    """GET /safe-to-spend?language=hi-IN

    pool = F, essentials_set_aside = L, spare = F - L in plan section 3.
    The essentials fields are null when the user has not given a daily amount.
    """
    model_config = ConfigDict(extra="forbid", json_schema_extra={
        "x-lines-sum-to": "pool_paise",
        "allOf": [
            _when("status", ["ok"],
                  {"missing": EMPTY, **{f: NOT_NULL for f in _SAFE_NUMBERS}},
                  {"missing": NOT_EMPTY, "lines": EMPTY, **{f: NULL for f in _SAFE_NUMBERS}}),
            _when("home_state", ["need_info"],
                  {"status": {"const": "need_info"}}, {"status": {"const": "ok"}}),
            _when("home_state", ["tight_month"],
                  {"essentials_shortfall_paise": {"minimum": 1, "type": "integer"}, "daily_guide_paise": NOT_NULL},
                  {"daily_guide_paise": NULL}),
        ],
    })
    status: Literal["ok", "need_info"]
    home_state: Literal["normal", "essentials_covered", "tight_month", "need_info"]
    message_text: str
    missing: list[MissingField]
    safe_today_paise: Optional[NonNegativePaise]
    pool_paise: Optional[Paise]
    shortfall_paise: Optional[NonNegativePaise]
    lines: list[Line]
    spent_today_paise: Optional[NonNegativePaise]
    days_left: Optional[Annotated[int, Field(strict=True, ge=1)]]
    next_income_date: Optional[date]
    essentials_set_aside_paise: Optional[NonNegativePaise]
    essentials_shortfall_paise: Optional[NonNegativePaise]
    essential_limit_today_paise: Optional[NonNegativePaise]
    daily_guide_paise: Optional[NonNegativePaise]
    as_of: Optional[AwareDatetime]
    balance_age_minutes: Optional[Count]
    is_stale: bool
    ledger_version: Count

    @model_validator(mode="after")
    def _shape(self) -> SafeToSpend:
        numbers = [getattr(self, f) for f in _SAFE_NUMBERS]
        if self.status == "ok":
            if self.missing or any(n is None for n in numbers):
                raise ValueError("ok needs every number and nothing missing")
            if sum(line.amount_paise for line in self.lines) != self.pool_paise:
                raise ValueError("lines must sum to pool_paise")
        elif not self.missing or self.lines or any(n is not None for n in numbers):
            raise ValueError("need_info names what is missing and shows no number")
        if (self.home_state == "need_info") != (self.status == "need_info"):
            raise ValueError("home_state and status disagree")
        if self.home_state == "tight_month":
            if not self.essentials_shortfall_paise or self.daily_guide_paise is None:
                raise ValueError("tight_month needs a shortfall and a daily guide")
        elif self.daily_guide_paise is not None:
            raise ValueError("daily_guide_paise is only for tight_month")
        return self


class AffordabilityRequest(Model):
    item: ShortText
    price_paise: PositivePaise
    essential: bool
    language: Language


class AffordabilityResponse(Model):
    model_config = ConfigDict(extra="forbid", json_schema_extra={
        "x-lines-sum-to": "left_after_paise",
        "allOf": [
            _when("verdict", ["WAIT"], {"wait_until": NOT_NULL}, {"wait_until": NULL, "wait_is_estimate": {"const": False}}),
            _when("verdict", ["ASK"],
                  {"missing": NOT_EMPTY, "lines": EMPTY, "left_after_paise": NULL, "safe_today_paise": NULL},
                  {"missing": EMPTY, "lines": NOT_EMPTY, "left_after_paise": NOT_NULL, "safe_today_paise": NOT_NULL}),
            _when("verdict", ["BUY"], {"safe_today_after_paise": NOT_NULL}, {"safe_today_after_paise": NULL, "caution": {"const": False}}),
        ],
    })
    verdict_id: UUID
    verdict: Literal["BUY", "WAIT", "SKIP", "ASK"]
    wait_until: Optional[date]
    wait_is_estimate: bool
    reason_code: Literal[
        "within_safe_today", "fits_spare_money", "within_essential_limit",
        "above_safe_today", "fits_next_cycle", "over_free_money",
        "would_use_essentials", "over_essential_limit", "missing_info",
    ]
    missing: list[MissingField]
    essential: bool
    price_paise: PositivePaise
    safe_today_paise: Optional[NonNegativePaise]
    safe_today_after_paise: Optional[NonNegativePaise]
    essentials_set_aside_paise: Optional[NonNegativePaise]
    essential_limit_today_paise: Optional[NonNegativePaise]
    left_after_paise: Optional[Paise]
    lines: list[Line]
    caution: bool
    reply_text: Annotated[str, Field(min_length=1, max_length=600)]
    coach_text: Optional[str]
    verify_status: VerifyStatus
    as_of: Optional[AwareDatetime]
    balance_age_minutes: Optional[Count]
    is_stale: bool
    ledger_version: Count

    @model_validator(mode="after")
    def _shape(self) -> AffordabilityResponse:
        ask = self.verdict == "ASK"
        if (self.wait_until is not None) != (self.verdict == "WAIT"):
            raise ValueError("wait_until goes with WAIT only")
        if self.wait_is_estimate and self.verdict != "WAIT":
            raise ValueError("wait_is_estimate goes with WAIT only")
        if bool(self.missing) != ask or bool(self.lines) == ask:
            raise ValueError("ASK names what is missing and shows no sums; other verdicts show sums")
        if (self.left_after_paise is None) != ask or (self.safe_today_paise is None) != ask:
            raise ValueError("ASK shows no numbers; other verdicts must")
        if not ask and sum(line.amount_paise for line in self.lines) != self.left_after_paise:
            raise ValueError("lines must sum to left_after_paise")
        if (self.safe_today_after_paise is not None) != (self.verdict == "BUY"):
            raise ValueError("safe_today_after_paise goes with BUY only")
        if self.caution and self.verdict != "BUY":
            raise ValueError("caution goes with BUY only")
        return self


class SpeechRequest(Model):
    verdict_id: UUID
    language: Language


class SpeechResponse(Model):
    """Always 200. When audio fails, text still arrives and audio_error says why.

    CONSENT_REQUIRED: a real user has not allowed sarvam_text, so nothing was sent.
    """
    model_config = ConfigDict(extra="forbid", json_schema_extra={
        "if": {"properties": {"audio_url": {"type": "null"}}},
        "then": {"properties": {"audio_error": NOT_NULL, "is_recorded": {"const": False}}},
        "else": {"properties": {"audio_error": NULL}},
    })
    text: Annotated[str, Field(min_length=1, max_length=600)]
    language: Language
    audio_url: Optional[str]
    audio_error: Optional[Literal["SARVAM_UNAVAILABLE", "SPEND_CAP_REACHED", "RATE_LIMITED", "CONSENT_REQUIRED"]]
    is_recorded: bool
    verify_status: VerifyStatus

    @model_validator(mode="after")
    def _audio(self) -> SpeechResponse:
        if (self.audio_url is None) != (self.audio_error is not None):
            raise ValueError("give either audio_url or audio_error")
        if self.is_recorded and self.audio_url is None:
            raise ValueError("is_recorded needs audio_url")
        return self


# ---------- bills and goals ----------

class BillInput(Model):
    """POST /bills and PUT /bills/{id}. A monthly bill keeps the day of due_date:
    the 31st falls on the last day of a shorter month, then on the 31st again."""
    name: ShortText
    amount_paise: PositivePaise
    due_date: date
    repeats: Literal["once", "monthly"]


class BillPaid(Model):
    """POST /bills/{id}/paid. transaction_id links the real payment, so it is counted once."""
    model_config = ConfigDict(extra="forbid", json_schema_extra=_when(
        "paid", [False], {"transaction_id": NULL}, {}))
    paid: bool
    transaction_id: Optional[UUID]

    @model_validator(mode="after")
    def _shape(self) -> BillPaid:
        if self.transaction_id is not None and not self.paid:
            raise ValueError("only a paid bill has a payment")
        return self


class Bill(Model):
    """One due date. Paying a monthly bill adds the next month's bill to the list."""
    model_config = ConfigDict(extra="forbid", json_schema_extra=_when(
        "status", ["paid"], {"paid_at": NOT_NULL}, {"paid_at": NULL, "transaction_id": NULL}))
    id: UUID
    version: Count
    name: ShortText
    amount_paise: PositivePaise
    due_date: date
    repeats: Literal["once", "monthly"]
    status: Literal["upcoming", "due_today", "overdue", "paid"]
    paid_at: Optional[AwareDatetime]
    transaction_id: Optional[UUID]

    @model_validator(mode="after")
    def _shape(self) -> Bill:
        if (self.paid_at is not None) != (self.status == "paid"):
            raise ValueError("paid_at goes with paid only")
        if self.transaction_id is not None and self.status != "paid":
            raise ValueError("only a paid bill has a payment")
        return self


class BillList(Model):
    items: list[Bill]


class GoalInput(Model):
    """POST /goals and PUT /goals/{id}.

    set_aside_per_cycle_paise is kept out of safe-to-spend until payday.
    saved_paise is already put away outside the balance. It only shows progress.
    """
    name: ShortText
    target_paise: PositivePaise
    target_date: Optional[date]
    set_aside_per_cycle_paise: NonNegativePaise
    saved_paise: NonNegativePaise


class Goal(GoalInput):
    """needed_per_cycle_paise: what reaches the target by its date. Null without a future date."""
    model_config = ConfigDict(extra="forbid", json_schema_extra=_when(
        "status", ["on_track", "behind", "not_possible"],
        {"needed_per_cycle_paise": NOT_NULL, "target_date": NOT_NULL}, {"needed_per_cycle_paise": NULL}))
    id: UUID
    version: Count
    status: Literal["done", "on_track", "behind", "not_possible", "no_date", "date_passed"]
    needed_per_cycle_paise: Optional[NonNegativePaise]

    @model_validator(mode="after")
    def _shape(self) -> Goal:
        dated = self.status in ("on_track", "behind", "not_possible")
        if (self.needed_per_cycle_paise is not None) != dated or (dated and self.target_date is None):
            raise ValueError("needed_per_cycle_paise goes with a future target date only")
        return self


class GoalList(Model):
    items: list[Goal]


# ---------- forecast ----------

class ForecastPurchase(Model):
    item: ShortText
    price_paise: PositivePaise
    buy_on: date


class ForecastRequest(Model):
    """POST /forecast. A body, not a query, so item names stay out of server logs."""
    purchase: ForecastPurchase
    language: Language


class ForecastBill(Model):
    bill_id: UUID
    name: ShortText
    amount_paise: PositivePaise


class ForecastDay(Model):
    """safe_paise: safe to spend that day if only essentials are spent before it. Null: not known.
    balance_paise: expected at the end of the day, after its bills, income and essentials."""
    date: date
    safe_paise: Optional[NonNegativePaise]
    balance_paise: Paise
    bills: list[ForecastBill]
    income_paise: NonNegativePaise


class ForecastPoint(Model):
    date: date
    balance_paise: Paise


class ForecastSeries(Model):
    """Consecutive days, today first. lowest is the first day with the smallest balance.
    runs_out_on is the first day that ends below zero, or null."""
    days: Annotated[list[ForecastDay], Field(min_length=1, max_length=31)]
    lowest: ForecastPoint
    runs_out_on: Optional[date]

    @model_validator(mode="after")
    def _shape(self) -> ForecastSeries:
        if any((b.date - a.date).days != 1 for a, b in zip(self.days, self.days[1:])):
            raise ValueError("days must be consecutive")
        low = min(self.days, key=lambda d: d.balance_paise)
        if (low.date, low.balance_paise) != (self.lowest.date, self.lowest.balance_paise):
            raise ValueError("lowest must match the days")
        if self.runs_out_on != next((d.date for d in self.days if d.balance_paise < 0), None):
            raise ValueError("runs_out_on must match the days")
        return self


class Forecast(Model):
    """GET /forecast?language= has no purchase. POST /forecast adds one to compare."""
    model_config = ConfigDict(extra="forbid", json_schema_extra={"allOf": [
        _when("status", ["ok"], {"missing": EMPTY, "base": NOT_NULL},
              {"missing": NOT_EMPTY, "base": NULL, "with_purchase": NULL}),
        {"if": {"properties": {"purchase": NULL}}, "then": {"properties": {"with_purchase": NULL}}},
        {"if": {"properties": {"status": {"const": "ok"}, "purchase": NOT_NULL}},
         "then": {"properties": {"with_purchase": NOT_NULL}}},
    ]})
    status: Literal["ok", "need_info"]
    missing: list[MissingField]
    message_text: Annotated[str, Field(min_length=1, max_length=600)]
    base: Optional[ForecastSeries]
    purchase: Optional[ForecastPurchase]
    with_purchase: Optional[ForecastSeries]
    income_counted: bool
    as_of: Optional[AwareDatetime]
    is_stale: bool
    ledger_version: Count

    @model_validator(mode="after")
    def _shape(self) -> Forecast:
        ok = self.status == "ok"
        if (self.base is not None) != ok or bool(self.missing) == ok:
            raise ValueError("ok has days and nothing missing; need_info names what is missing")
        if (self.with_purchase is not None) != (ok and self.purchase is not None):
            raise ValueError("with_purchase goes with a purchase only")
        if self.base and self.with_purchase:
            if [d.date for d in self.base.days] != [d.date for d in self.with_purchase.days]:
                raise ValueError("both series cover the same days")
        return self


# ---------- leaks ----------

class LeakPayment(Model):
    transaction_id: UUID
    event_time: AwareDatetime
    merchant: Optional[ShortText]
    amount_paise: PositivePaise


class Leak(Model):
    """Rent, EMI, bills and yearly plans are never leaks. Code writes both texts.

    For price_rise, the cost is only the increase. id stays the same between calls.
    """
    id: ShortText
    kind: Literal["repeat_autopay", "price_rise", "duplicate_subscription", "small_daily_spends", "fee"]
    merchant: Optional[ShortText]
    finding_text: Annotated[str, Field(min_length=1, max_length=300)]
    evidence: Annotated[list[LeakPayment], Field(min_length=1)]
    monthly_paise: PositivePaise
    yearly_paise: PositivePaise
    confidence: Confidence
    next_step_text: Annotated[str, Field(min_length=1, max_length=300)]


class LeakList(Model):
    """GET /leaks?language=. Largest yearly cost first. A payment is evidence for one leak only."""
    model_config = ConfigDict(extra="forbid", json_schema_extra=_when(
        "status", ["not_enough_data"], {"items": EMPTY, "total_yearly_paise": {"const": 0}}, {}))
    status: Literal["ok", "not_enough_data"]
    items: list[Leak]
    total_yearly_paise: NonNegativePaise
    checked_from: Optional[date]
    checked_to: Optional[date]
    ledger_version: Count

    @model_validator(mode="after")
    def _shape(self) -> LeakList:
        if self.status == "not_enough_data" and self.items:
            raise ValueError("not_enough_data has no items")
        if sum(leak.yearly_paise for leak in self.items) != self.total_yearly_paise:
            raise ValueError("total_yearly_paise must be the sum of the items")
        ids = [p.transaction_id for leak in self.items for p in leak.evidence]
        if len(ids) != len(set(ids)):
            raise ValueError("a payment can be evidence only once")
        return self


# ---------- spending ----------

class SpendingCategory(Model):
    category: Category
    this_month_paise: NonNegativePaise
    last_month_paise: Optional[NonNegativePaise]


class Spending(Model):
    """GET /spending?language=. This month so far, and last month up to the same day.

    not_enough_data: no payments from last month, so every last_month field is null.
    Largest this month first. Code writes finding_text.
    """
    model_config = ConfigDict(extra="forbid", json_schema_extra=_when(
        "status", ["ok"],
        {"last_month_total_paise": NOT_NULL, "last_month_from": NOT_NULL, "last_month_to": NOT_NULL,
         "items": {"items": {"properties": {"last_month_paise": NOT_NULL}}}},
        {"last_month_total_paise": NULL, "last_month_from": NULL, "last_month_to": NULL,
         "items": {"items": {"properties": {"last_month_paise": NULL}}}}))
    status: Literal["ok", "not_enough_data"]
    this_month_from: date
    this_month_to: date
    last_month_from: Optional[date]
    last_month_to: Optional[date]
    items: list[SpendingCategory]
    this_month_total_paise: NonNegativePaise
    last_month_total_paise: Optional[NonNegativePaise]
    finding_text: Annotated[str, Field(min_length=1, max_length=300)]
    ledger_version: Count

    @model_validator(mode="after")
    def _shape(self) -> Spending:
        last = [i.last_month_paise for i in self.items]
        fields = [self.last_month_total_paise, self.last_month_from, self.last_month_to, *last]
        if any((v is not None) != (self.status == "ok") for v in fields):
            raise ValueError("last month is given only when status is ok")
        if sum(i.this_month_paise for i in self.items) != self.this_month_total_paise:
            raise ValueError("this_month_total_paise must be the sum of the items")
        if self.status == "ok" and sum(last) != self.last_month_total_paise:
            raise ValueError("last_month_total_paise must be the sum of the items")
        if len({i.category for i in self.items}) != len(self.items):
            raise ValueError("each category appears once")
        return self


class Recap(Model):
    """GET /recap?language=. The last seven days, today included. Code writes every line.

    previous_paise is null when no payment is older than the seven days before.
    """
    model_config = ConfigDict(extra="forbid", json_schema_extra={
        "if": {"properties": {"total_paise": {"const": 0}}},
        "then": {"properties": {"top_category": NULL}},
        "else": {"properties": {"top_category": NOT_NULL}},
    })
    from_day: date
    to_day: date
    total_paise: NonNegativePaise
    previous_paise: Optional[NonNegativePaise]
    top_category: Optional[Category]
    lines: Annotated[list[Annotated[str, Field(min_length=1, max_length=300)]], Field(min_length=1, max_length=5)]
    ledger_version: Count

    @model_validator(mode="after")
    def _shape(self) -> Recap:
        if (self.top_category is not None) != (self.total_paise > 0):
            raise ValueError("top_category is given exactly when something was spent")
        return self


class AccountExport(Model):
    """GET /export. Everything the person can see in the app. No key, code or token."""
    exported_at: AwareDatetime
    profile: Profile
    transactions: list[Transaction]
    drafts: list[Draft]
    bills: list[Bill]
    goals: list[Goal]


# ---------- agent team ----------

class AgentAskRequest(Model):
    question: Annotated[str, Field(min_length=1, max_length=500)]
    language: Language


class ShopSuggestion(Model):
    """A category to check for a shop that has none. The person's tap saves it, nothing else does."""
    transaction: Transaction  # the newest payment; PUT /transactions/{id} with the category accepts it
    payments: Annotated[int, Field(strict=True, ge=1)]
    category: Category
    similar_to: Optional[ShortText]  # the marked shop it resembles, or null when Prism chose


class ShopSuggestionList(Model):
    """POST /shops/suggestions. Empty when there is nothing to mark, or nothing was clear."""
    items: Annotated[list[ShopSuggestion], Field(max_length=8)]


class CallStart(Model):
    """POST /calls. The Idempotency-Key becomes the call's id."""
    language: Language


class CallTicket(Model):
    """What the browser needs to start one call. It never holds the Sarvam key."""
    call_id: UUID
    org_id: ShortText
    workspace_id: ShortText
    app_id: ShortText
    version: Annotated[int, Field(strict=True, ge=1)]
    call_pass: str = Field(min_length=43)  # read-only, for this call only
    language_name: ShortText
    max_seconds: Annotated[int, Field(strict=True, ge=1)]


class CallAddress(Model):
    """The one-time address of a call, in the form Sarvam's browser kit expects."""
    url: Annotated[str, Field(pattern=r"^wss://")]
    reference_id: Annotated[str, Field(min_length=1)]


class CallAnswer(Model):
    """What a voice agent tool gets: one sentence written by code."""
    message: Annotated[str, Field(min_length=1)]


class CallFact(Model):
    """A sentence given to the agent. price_paise is the price it heard, or null."""
    text: Annotated[str, Field(min_length=1)]
    price_paise: Optional[PositivePaise]


class CallFacts(Model):
    """GET /calls/{id}. The exact sentences, to check against what was heard."""
    active: bool
    items: list[CallFact]


class HeardQuestion(Model):
    """POST /agents/heard: what Saaras heard, for the person to check. It is not stored."""
    question: Annotated[str, Field(min_length=1, max_length=500)]


class AgentReplyRequest(Model):
    """The price a paused question is waiting for, as the person typed it."""
    reply: Annotated[str, Field(min_length=1, max_length=60)]


class AgentStep(Model):
    """SSE event `step`. Sent when the work really happens, never replayed or made up.

    did_text is written by code: no user text, no amounts, no model output.
    """
    model_config = ConfigDict(extra="forbid", json_schema_extra=_when(
        "status", ["started"], {"ms": NULL}, {"ms": NOT_NULL}))
    type: Literal["step"]
    seq: Annotated[int, Field(strict=True, ge=1)]
    agent: Literal["planner", "forecaster", "leak_detective", "buy_advisor", "coach", "checker"]
    engine: Literal["code", "sarvam-105b", "deepseekv4.1-flash-1214", "sarvam-prism", "mayura:v1", "sarvam-translate:v1"]
    status: Literal["started", "done", "failed", "skipped"]
    did_text: Annotated[str, Field(min_length=1, max_length=120)]
    ms: Optional[Count]

    @model_validator(mode="after")
    def _shape(self) -> AgentStep:
        if (self.ms is None) != (self.status == "started"):
            raise ValueError("ms is set once the step has ended")
        return self


_ANSWER_DATA = ("safe_to_spend", "affordability", "forecast", "leaks")


class AgentAnswer(Model):
    """SSE event `answer`. Always the last event, exactly one.

    reply_text comes from code, holds every number and fits SpeechResponse. coach_text is model text without numbers.
    reduced_reason says why Sarvam's models did not take part; the code answer still stands.
    """
    model_config = ConfigDict(extra="forbid", json_schema_extra={"allOf": [
        _when("kind", ["clarify", "refused"], {f: NULL for f in _ANSWER_DATA}, {}),
        _when("kind", ["clarify"], {}, {"waiting_for": NULL}),
    ]})
    type: Literal["answer"]
    answer_id: UUID
    kind: Literal["answer", "clarify", "refused"]
    language: Language
    reply_text: Annotated[str, Field(min_length=1, max_length=600)]
    coach_text: Optional[Annotated[str, Field(min_length=1, max_length=600)]]
    verify_status: VerifyStatus
    reduced_reason: Optional[Literal[
        "SARVAM_UNAVAILABLE", "SPEND_CAP_REACHED", "RATE_LIMITED", "CONSENT_REQUIRED", "TIMEOUT",
    ]]
    safe_to_spend: Optional[SafeToSpend]
    affordability: Optional[AffordabilityResponse]
    forecast: Optional[Forecast]
    leaks: Optional[LeakList]
    # Set when the question is paused: POST /agents/answers/{id}/reply carries on.
    waiting_for: Optional[Literal["price"]] = None

    @model_validator(mode="after")
    def _shape(self) -> AgentAnswer:
        if self.waiting_for and self.kind != "clarify":
            raise ValueError("only a clarify answer waits for something")
        if self.kind != "answer" and any(getattr(self, f) is not None for f in _ANSWER_DATA):
            raise ValueError("only an answer carries data")
        return self


# ---------- errors ----------

class ErrorBody(Model):
    code: Literal[
        "VALIDATION", "UNAUTHENTICATED", "CONSENT_REQUIRED", "NOT_FOUND",
        "IDEMPOTENCY_CONFLICT", "VERSION_CONFLICT", "TOO_LARGE",
        "RATE_LIMITED", "SPEND_CAP_REACHED", "SARVAM_UNAVAILABLE", "DATABASE_UNAVAILABLE", "INTERNAL",
    ]
    message: str
    retryable: bool
    retry_after_s: Optional[Count]
    details: dict[str, Any]
    request_id: str


class ErrorResponse(Model):
    error: ErrorBody


HTTP_STATUS: dict[str, int] = {
    "VALIDATION": 422, "UNAUTHENTICATED": 401, "CONSENT_REQUIRED": 403,
    "NOT_FOUND": 404, "IDEMPOTENCY_CONFLICT": 409, "VERSION_CONFLICT": 409,
    "TOO_LARGE": 413, "RATE_LIMITED": 429, "SPEND_CAP_REACHED": 429,
    "SARVAM_UNAVAILABLE": 503, "DATABASE_UNAVAILABLE": 503, "INTERNAL": 500,
}

# Everything that crosses the wire on its own. Order is the order in types.ts.
WIRE_MODELS: tuple[type[Model], ...] = (
    DemoSession, AccountSession, RecoveryCode, LoginRequest, Profile, ConsentRequest, CaptureNotification, CaptureManual,
    CallStart, CallTicket, CallAddress, CallAnswer, CallFacts,
    CaptureVoiceMeta, CaptureImageMeta, CaptureResult, CaptureStatus,
    TransactionDetail, TransactionList, DraftList, DraftConfirm,
    DraftConfirmMany, CaptureResultList, StatementNext, SafeToSpend,
    AffordabilityRequest, AffordabilityResponse, SpeechRequest, SpeechResponse,
    ErrorResponse,
    BillInput, BillPaid, Bill, BillList, GoalInput, Goal, GoalList,
    ForecastRequest, Forecast, LeakList, Recap, AccountExport, Spending, ShopSuggestionList, AgentAskRequest, HeardQuestion, AgentReplyRequest, AgentStep, AgentAnswer,
)
