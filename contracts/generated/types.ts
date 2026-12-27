/* Generated from contracts/models.py. Do not edit. Run: python -m contracts.export */

/**
 * Generated from contracts/models.py. Do not edit.
 */
export interface Contracts {
  DemoSession?: DemoSession;
  AccountSession?: AccountSession;
  RecoveryCode?: RecoveryCode;
  LoginRequest?: LoginRequest;
  Profile?: Profile;
  ConsentRequest?: ConsentRequest;
  CaptureNotification?: CaptureNotification;
  CaptureManual?: CaptureManual;
  CallStart?: CallStart;
  CallTicket?: CallTicket;
  CallAddress?: CallAddress;
  CallAnswer?: CallAnswer;
  CallFacts?: CallFacts;
  CaptureVoiceMeta?: CaptureVoiceMeta;
  CaptureImageMeta?: CaptureImageMeta;
  CaptureResult?: CaptureResult;
  CaptureStatus?: CaptureStatus;
  TransactionDetail?: TransactionDetail;
  TransactionList?: TransactionList;
  DraftList?: DraftList;
  DraftConfirm?: DraftConfirm;
  DraftConfirmMany?: DraftConfirmMany;
  CaptureResultList?: CaptureResultList;
  StatementNext?: StatementNext;
  SafeToSpend?: SafeToSpend;
  AffordabilityRequest?: AffordabilityRequest;
  AffordabilityResponse?: AffordabilityResponse;
  SpeechRequest?: SpeechRequest;
  SpeechResponse?: SpeechResponse;
  ErrorResponse?: ErrorResponse;
  BillInput?: BillInput;
  BillPaid?: BillPaid;
  Bill?: Bill;
  BillList?: BillList;
  GoalInput?: GoalInput;
  Goal?: Goal;
  GoalList?: GoalList;
  ForecastRequest?: ForecastRequest;
  Forecast?: Forecast;
  LeakList?: LeakList;
  Recap?: Recap;
  AccountExport?: AccountExport;
  Spending?: Spending;
  ShopSuggestionList?: ShopSuggestionList;
  AgentAskRequest?: AgentAskRequest;
  HeardQuestion?: HeardQuestion;
  AgentReplyRequest?: AgentReplyRequest;
  AgentStep?: AgentStep;
  AgentAnswer?: AgentAnswer;
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "DemoSession".
 */
export interface DemoSession {
  token: string;
  expires_at: string;
  is_demo: true;
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "AccountSession".
 */
export interface AccountSession {
  account_id: string;
  token: string;
  is_demo: false;
  warning: string;
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "RecoveryCode".
 */
export interface RecoveryCode {
  recovery_code: string;
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "LoginRequest".
 */
export interface LoginRequest {
  email: string;
  password: string;
}
/**
 * What the user tells us. next_income_paise is an estimate, never cash in hand.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "Profile".
 */
export interface Profile {
  language: "en-IN" | "hi-IN" | "bn-IN" | "ta-IN" | "te-IN" | "kn-IN" | "ml-IN" | "mr-IN" | "gu-IN" | "pa-IN" | "od-IN";
  balance_paise: number | null;
  balance_as_of: string | null;
  next_income_date: string | null;
  next_income_paise: number | null;
  income_confirmed: boolean;
  buffer_paise: number;
  daily_essentials_paise: number | null;
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "ConsentRequest".
 */
export interface ConsentRequest {
  purpose:
    "notification_capture" | "sarvam_voice" | "sarvam_image" | "sarvam_statement" | "sarvam_text" | "sarvam_own_voice";
  granted: boolean;
  policy_version: string;
  language: "en-IN" | "hi-IN" | "bn-IN" | "ta-IN" | "te-IN" | "kn-IN" | "ml-IN" | "mr-IN" | "gu-IN" | "pa-IN" | "od-IN";
}
/**
 * Fields parsed on the phone. Raw or masked text is never uploaded.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "CaptureNotification".
 */
export interface CaptureNotification {
  device_id: string;
  source_app: string;
  source_kind: "upi_app" | "bank_app" | "sms_app";
  sender: string | null;
  txn_type:
    | "spend"
    | "refund"
    | "cashback"
    | "income"
    | "self_transfer"
    | "atm"
    | "wallet_topup"
    | "card_bill"
    | "emi"
    | "lending"
    | "unknown";
  direction: "debit" | "credit";
  status: "success" | "pending" | "failed" | "reversed";
  amount_paise: number | null;
  currency: "INR";
  original_amount_minor: number | null;
  original_currency: string | null;
  merchant_raw: string | null;
  ref_id: string | null;
  account_last4: string | null;
  balance_paise: number | null;
  balance_as_of: string | null;
  event_time: string;
  posted_at: string;
  fingerprint: string;
  parser_version: string;
  confidence: number;
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "CaptureManual".
 */
export interface CaptureManual {
  txn_type:
    | "spend"
    | "refund"
    | "cashback"
    | "income"
    | "self_transfer"
    | "atm"
    | "wallet_topup"
    | "card_bill"
    | "emi"
    | "lending"
    | "unknown";
  direction: "debit" | "credit";
  amount_paise: number;
  merchant: string | null;
  category:
    | (
        | "food"
        | "groceries"
        | "travel"
        | "bills"
        | "rent"
        | "shopping"
        | "health"
        | "education"
        | "entertainment"
        | "transfer"
        | "other"
      )
    | null;
  essential: boolean;
  account_last4: string | null;
  event_time: string;
}
/**
 * POST /calls. The Idempotency-Key becomes the call's id.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "CallStart".
 */
export interface CallStart {
  language: "en-IN" | "hi-IN" | "bn-IN" | "ta-IN" | "te-IN" | "kn-IN" | "ml-IN" | "mr-IN" | "gu-IN" | "pa-IN" | "od-IN";
}
/**
 * What the browser needs to start one call. It never holds the Sarvam key.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "CallTicket".
 */
export interface CallTicket {
  call_id: string;
  org_id: string;
  workspace_id: string;
  app_id: string;
  version: number;
  call_pass: string;
  language_name: string;
  max_seconds: number;
}
/**
 * The one-time address of a call, in the form Sarvam's browser kit expects.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "CallAddress".
 */
export interface CallAddress {
  url: string;
  reference_id: string;
}
/**
 * What a voice agent tool gets: one sentence written by code.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "CallAnswer".
 */
export interface CallAnswer {
  message: string;
}
/**
 * GET /calls/{id}. The exact sentences, to check against what was heard.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "CallFacts".
 */
export interface CallFacts {
  active: boolean;
  items: CallFact[];
}
/**
 * A sentence given to the agent. price_paise is the price it heard, or null.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "CallFact".
 */
export interface CallFact {
  text: string;
  price_paise: number | null;
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "CaptureVoiceMeta".
 */
export interface CaptureVoiceMeta {
  duration_ms: number;
  language_hint:
    | ("en-IN" | "hi-IN" | "bn-IN" | "ta-IN" | "te-IN" | "kn-IN" | "ml-IN" | "mr-IN" | "gu-IN" | "pa-IN" | "od-IN")
    | null;
  intent_hint: "expense" | "question";
  recorded_at: string;
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "CaptureImageMeta".
 */
export interface CaptureImageMeta {
  kind: "receipt" | "screenshot";
  taken_at: string | null;
}
/**
 * updated: a later alert changed the status of a payment we already have.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "CaptureResult".
 */
export interface CaptureResult {
  capture_id: string;
  outcome: "processing" | "created" | "merged" | "updated" | "review" | "ignored" | "failed";
  reason:
    | "high_confidence"
    | "matched_ref"
    | "matched_without_ref"
    | "repost"
    | "status_change"
    | "user_entered"
    | "needs_review"
    | "not_a_payment"
    | "job_running"
    | "unreadable";
  transaction: Transaction | null;
  draft: Draft | null;
  undo_until: string | null;
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "Transaction".
 */
export interface Transaction {
  id: string;
  version: number;
  txn_type:
    | "spend"
    | "refund"
    | "cashback"
    | "income"
    | "self_transfer"
    | "atm"
    | "wallet_topup"
    | "card_bill"
    | "emi"
    | "lending"
    | "unknown";
  direction: "debit" | "credit";
  status: "success" | "pending" | "failed" | "reversed";
  amount_paise: number;
  merchant: string | null;
  category:
    | (
        | "food"
        | "groceries"
        | "travel"
        | "bills"
        | "rent"
        | "shopping"
        | "health"
        | "education"
        | "entertainment"
        | "transfer"
        | "other"
      )
    | null;
  essential: boolean;
  ref_id: string | null;
  account_last4: string | null;
  event_time: string;
  source: "notification" | "manual" | "voice" | "image" | "statement";
  confidence: number;
  evidence_count: number;
  is_demo: boolean;
  deleted_at: string | null;
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "Draft".
 */
export interface Draft {
  id: string;
  version: number;
  proposed: DraftProposal;
  missing: ("amount" | "merchant" | "event_time" | "same_or_new")[];
  reason:
    "low_confidence" | "possible_duplicate" | "conflict" | "foreign_currency" | "missing_field" | "untrusted_sender";
  possible_duplicate_of: string | null;
  status: "open" | "confirmed" | "rejected";
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "DraftProposal".
 */
export interface DraftProposal {
  txn_type:
    | "spend"
    | "refund"
    | "cashback"
    | "income"
    | "self_transfer"
    | "atm"
    | "wallet_topup"
    | "card_bill"
    | "emi"
    | "lending"
    | "unknown";
  direction: "debit" | "credit";
  amount_paise: number | null;
  original_amount_minor: number | null;
  original_currency: string | null;
  merchant: string | null;
  category:
    | (
        | "food"
        | "groceries"
        | "travel"
        | "bills"
        | "rent"
        | "shopping"
        | "health"
        | "education"
        | "entertainment"
        | "transfer"
        | "other"
      )
    | null;
  essential: boolean;
  account_last4: string | null;
  event_time: string | null;
}
/**
 * GET /captures/{id}. Voice, image and statement captures can hold several payments.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "CaptureStatus".
 */
export interface CaptureStatus {
  capture_id: string;
  state: "processing" | "done" | "failed";
  results: CaptureResult[];
  statement?: StatementSummary | null;
}
/**
 * What one bank statement held. The three payment counts are for this upload only.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "StatementSummary".
 */
export interface StatementSummary {
  from_day: string | null;
  to_day: string | null;
  rows_read: number;
  already_saved: number;
  to_add: number;
  to_check: number;
  unclear: number;
  closing_balance_paise: number | null;
  income: StatementSuggestion[];
  bills: StatementSuggestion[];
}
/**
 * Something seen in a statement. The person confirms it before it is used.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "StatementSuggestion".
 */
export interface StatementSuggestion {
  label: string;
  amount_paise: number;
  day_of_month: number;
  seen: number;
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "TransactionDetail".
 */
export interface TransactionDetail {
  transaction: Transaction;
  evidence: Evidence[];
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "Evidence".
 */
export interface Evidence {
  id: string;
  transaction_id: string;
  capture_id: string;
  source: "notification" | "manual" | "voice" | "image" | "statement";
  source_app: string | null;
  ref_id: string | null;
  event_time: string;
  confidence: number;
}
/**
 * GET /transactions, and the result of splitting a merged payment.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "TransactionList".
 */
export interface TransactionList {
  items: Transaction[];
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "DraftList".
 */
export interface DraftList {
  items: Draft[];
}
/**
 * The user's final values. merge_into is set when they say it is the same payment.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "DraftConfirm".
 */
export interface DraftConfirm {
  final: CaptureManual;
  merge_into: string | null;
}
/**
 * Save drafts exactly as shown. All of them are saved, or none.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "DraftConfirmMany".
 */
export interface DraftConfirmMany {
  drafts: DraftRef[];
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "DraftRef".
 */
export interface DraftRef {
  id: string;
  version: number;
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "CaptureResultList".
 */
export interface CaptureResultList {
  results: CaptureResult[];
}
/**
 * GET /statements/next. month is YYYY-MM, the month a statement is still missing for.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "StatementNext".
 */
export interface StatementNext {
  ask: boolean;
  month: string | null;
  reason: ("setup" | "monthly") | null;
}
/**
 * GET /safe-to-spend?language=hi-IN
 *
 * pool = F, essentials_set_aside = L, spare = F - L in plan section 3.
 * The essentials fields are null when the user has not given a daily amount.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "SafeToSpend".
 */
export interface SafeToSpend {
  status: "ok" | "need_info";
  home_state: "normal" | "essentials_covered" | "tight_month" | "need_info";
  message_text: string;
  missing: ("balance" | "fresh_balance" | "next_income_date")[];
  safe_today_paise: number | null;
  pool_paise: number | null;
  shortfall_paise: number | null;
  lines: Line[];
  spent_today_paise: number | null;
  days_left: number | null;
  next_income_date: string | null;
  essentials_set_aside_paise: number | null;
  essentials_shortfall_paise: number | null;
  essential_limit_today_paise: number | null;
  daily_guide_paise: number | null;
  as_of: string | null;
  balance_age_minutes: number | null;
  is_stale: boolean;
  ledger_version: number;
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "Line".
 */
export interface Line {
  key:
    | "balance"
    | "bills_due"
    | "goal_set_aside"
    | "buffer"
    | "unreflected_pending"
    | "pool"
    | "essentials"
    | "safe_today"
    | "essential_limit"
    | "price";
  amount_paise: number;
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "AffordabilityRequest".
 */
export interface AffordabilityRequest {
  item: string;
  price_paise: number;
  essential: boolean;
  language: "en-IN" | "hi-IN" | "bn-IN" | "ta-IN" | "te-IN" | "kn-IN" | "ml-IN" | "mr-IN" | "gu-IN" | "pa-IN" | "od-IN";
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "AffordabilityResponse".
 */
export interface AffordabilityResponse {
  verdict_id: string;
  verdict: "BUY" | "WAIT" | "SKIP" | "ASK";
  wait_until: string | null;
  wait_is_estimate: boolean;
  reason_code:
    | "within_safe_today"
    | "fits_spare_money"
    | "within_essential_limit"
    | "above_safe_today"
    | "fits_next_cycle"
    | "over_free_money"
    | "would_use_essentials"
    | "over_essential_limit"
    | "missing_info";
  missing: ("balance" | "fresh_balance" | "next_income_date")[];
  essential: boolean;
  price_paise: number;
  safe_today_paise: number | null;
  safe_today_after_paise: number | null;
  essentials_set_aside_paise: number | null;
  essential_limit_today_paise: number | null;
  left_after_paise: number | null;
  lines: Line[];
  caution: boolean;
  reply_text: string;
  coach_text: string | null;
  verify_status: "pass" | "retry_pass" | "fallback";
  as_of: string | null;
  balance_age_minutes: number | null;
  is_stale: boolean;
  ledger_version: number;
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "SpeechRequest".
 */
export interface SpeechRequest {
  verdict_id: string;
  language: "en-IN" | "hi-IN" | "bn-IN" | "ta-IN" | "te-IN" | "kn-IN" | "ml-IN" | "mr-IN" | "gu-IN" | "pa-IN" | "od-IN";
}
/**
 * Always 200. When audio fails, text still arrives and audio_error says why.
 *
 * CONSENT_REQUIRED: a real user has not allowed sarvam_text, so nothing was sent.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "SpeechResponse".
 */
export interface SpeechResponse {
  text: string;
  language: "en-IN" | "hi-IN" | "bn-IN" | "ta-IN" | "te-IN" | "kn-IN" | "ml-IN" | "mr-IN" | "gu-IN" | "pa-IN" | "od-IN";
  audio_url: string | null;
  audio_error: ("SARVAM_UNAVAILABLE" | "SPEND_CAP_REACHED" | "RATE_LIMITED" | "CONSENT_REQUIRED") | null;
  is_recorded: boolean;
  verify_status: "pass" | "retry_pass" | "fallback";
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "ErrorResponse".
 */
export interface ErrorResponse {
  error: ErrorBody;
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "ErrorBody".
 */
export interface ErrorBody {
  code:
    | "VALIDATION"
    | "UNAUTHENTICATED"
    | "CONSENT_REQUIRED"
    | "NOT_FOUND"
    | "IDEMPOTENCY_CONFLICT"
    | "VERSION_CONFLICT"
    | "TOO_LARGE"
    | "RATE_LIMITED"
    | "SPEND_CAP_REACHED"
    | "SARVAM_UNAVAILABLE"
    | "DATABASE_UNAVAILABLE"
    | "INTERNAL";
  message: string;
  retryable: boolean;
  retry_after_s: number | null;
  details: {
    [k: string]: unknown;
  };
  request_id: string;
}
/**
 * POST /bills and PUT /bills/{id}. A monthly bill keeps the day of due_date:
 * the 31st falls on the last day of a shorter month, then on the 31st again.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "BillInput".
 */
export interface BillInput {
  name: string;
  amount_paise: number;
  due_date: string;
  repeats: "once" | "monthly";
}
/**
 * POST /bills/{id}/paid. transaction_id links the real payment, so it is counted once.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "BillPaid".
 */
export interface BillPaid {
  paid: boolean;
  transaction_id: string | null;
}
/**
 * One due date. Paying a monthly bill adds the next month's bill to the list.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "Bill".
 */
export interface Bill {
  id: string;
  version: number;
  name: string;
  amount_paise: number;
  due_date: string;
  repeats: "once" | "monthly";
  status: "upcoming" | "due_today" | "overdue" | "paid";
  paid_at: string | null;
  transaction_id: string | null;
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "BillList".
 */
export interface BillList {
  items: Bill[];
}
/**
 * POST /goals and PUT /goals/{id}.
 *
 * set_aside_per_cycle_paise is kept out of safe-to-spend until payday.
 * saved_paise is already put away outside the balance. It only shows progress.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "GoalInput".
 */
export interface GoalInput {
  name: string;
  target_paise: number;
  target_date: string | null;
  set_aside_per_cycle_paise: number;
  saved_paise: number;
}
/**
 * needed_per_cycle_paise: what reaches the target by its date. Null without a future date.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "Goal".
 */
export interface Goal {
  name: string;
  target_paise: number;
  target_date: string | null;
  set_aside_per_cycle_paise: number;
  saved_paise: number;
  id: string;
  version: number;
  status: "done" | "on_track" | "behind" | "not_possible" | "no_date" | "date_passed";
  needed_per_cycle_paise: number | null;
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "GoalList".
 */
export interface GoalList {
  items: Goal[];
}
/**
 * POST /forecast. A body, not a query, so item names stay out of server logs.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "ForecastRequest".
 */
export interface ForecastRequest {
  purchase: ForecastPurchase;
  language: "en-IN" | "hi-IN" | "bn-IN" | "ta-IN" | "te-IN" | "kn-IN" | "ml-IN" | "mr-IN" | "gu-IN" | "pa-IN" | "od-IN";
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "ForecastPurchase".
 */
export interface ForecastPurchase {
  item: string;
  price_paise: number;
  buy_on: string;
}
/**
 * GET /forecast?language= has no purchase. POST /forecast adds one to compare.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "Forecast".
 */
export interface Forecast {
  status: "ok" | "need_info";
  missing: ("balance" | "fresh_balance" | "next_income_date")[];
  message_text: string;
  base: ForecastSeries | null;
  purchase: ForecastPurchase | null;
  with_purchase: ForecastSeries | null;
  income_counted: boolean;
  as_of: string | null;
  is_stale: boolean;
  ledger_version: number;
}
/**
 * Consecutive days, today first. lowest is the first day with the smallest balance.
 * runs_out_on is the first day that ends below zero, or null.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "ForecastSeries".
 */
export interface ForecastSeries {
  days: ForecastDay[];
  lowest: ForecastPoint;
  runs_out_on: string | null;
}
/**
 * safe_paise: safe to spend that day if only essentials are spent before it. Null: not known.
 * balance_paise: expected at the end of the day, after its bills, income and essentials.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "ForecastDay".
 */
export interface ForecastDay {
  date: string;
  safe_paise: number | null;
  balance_paise: number;
  bills: ForecastBill[];
  income_paise: number;
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "ForecastBill".
 */
export interface ForecastBill {
  bill_id: string;
  name: string;
  amount_paise: number;
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "ForecastPoint".
 */
export interface ForecastPoint {
  date: string;
  balance_paise: number;
}
/**
 * GET /leaks?language=. Largest yearly cost first. A payment is evidence for one leak only.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "LeakList".
 */
export interface LeakList {
  status: "ok" | "not_enough_data";
  items: Leak[];
  total_yearly_paise: number;
  checked_from: string | null;
  checked_to: string | null;
  ledger_version: number;
}
/**
 * Rent, EMI, bills and yearly plans are never leaks. Code writes both texts.
 *
 * For price_rise, the cost is only the increase. id stays the same between calls.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "Leak".
 */
export interface Leak {
  id: string;
  kind: "repeat_autopay" | "price_rise" | "duplicate_subscription" | "small_daily_spends" | "fee";
  merchant: string | null;
  finding_text: string;
  evidence: LeakPayment[];
  monthly_paise: number;
  yearly_paise: number;
  confidence: number;
  next_step_text: string;
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "LeakPayment".
 */
export interface LeakPayment {
  transaction_id: string;
  event_time: string;
  merchant: string | null;
  amount_paise: number;
}
/**
 * GET /recap?language=. The last seven days, today included. Code writes every line.
 *
 * previous_paise is null when no payment is older than the seven days before.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "Recap".
 */
export interface Recap {
  from_day: string;
  to_day: string;
  total_paise: number;
  previous_paise: number | null;
  top_category:
    | (
        | "food"
        | "groceries"
        | "travel"
        | "bills"
        | "rent"
        | "shopping"
        | "health"
        | "education"
        | "entertainment"
        | "transfer"
        | "other"
      )
    | null;
  lines: string[];
  ledger_version: number;
}
/**
 * GET /export. Everything the person can see in the app. No key, code or token.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "AccountExport".
 */
export interface AccountExport {
  exported_at: string;
  profile: Profile;
  transactions: Transaction[];
  drafts: Draft[];
  bills: Bill[];
  goals: Goal[];
}
/**
 * GET /spending?language=. This month so far, and last month up to the same day.
 *
 * not_enough_data: no payments from last month, so every last_month field is null.
 * Largest this month first. Code writes finding_text.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "Spending".
 */
export interface Spending {
  status: "ok" | "not_enough_data";
  this_month_from: string;
  this_month_to: string;
  last_month_from: string | null;
  last_month_to: string | null;
  items: SpendingCategory[];
  this_month_total_paise: number;
  last_month_total_paise: number | null;
  finding_text: string;
  ledger_version: number;
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "SpendingCategory".
 */
export interface SpendingCategory {
  category:
    | "food"
    | "groceries"
    | "travel"
    | "bills"
    | "rent"
    | "shopping"
    | "health"
    | "education"
    | "entertainment"
    | "transfer"
    | "other";
  this_month_paise: number;
  last_month_paise: number | null;
}
/**
 * POST /shops/suggestions. Empty when there is nothing to mark, or nothing was clear.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "ShopSuggestionList".
 */
export interface ShopSuggestionList {
  items: ShopSuggestion[];
}
/**
 * A category to check for a shop that has none. The person's tap saves it, nothing else does.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "ShopSuggestion".
 */
export interface ShopSuggestion {
  transaction: Transaction;
  payments: number;
  category:
    | "food"
    | "groceries"
    | "travel"
    | "bills"
    | "rent"
    | "shopping"
    | "health"
    | "education"
    | "entertainment"
    | "transfer"
    | "other";
  similar_to: string | null;
}
/**
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "AgentAskRequest".
 */
export interface AgentAskRequest {
  question: string;
  language: "en-IN" | "hi-IN" | "bn-IN" | "ta-IN" | "te-IN" | "kn-IN" | "ml-IN" | "mr-IN" | "gu-IN" | "pa-IN" | "od-IN";
}
/**
 * POST /agents/heard: what Saaras heard, for the person to check. It is not stored.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "HeardQuestion".
 */
export interface HeardQuestion {
  question: string;
}
/**
 * The price a paused question is waiting for, as the person typed it.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "AgentReplyRequest".
 */
export interface AgentReplyRequest {
  reply: string;
}
/**
 * SSE event `step`. Sent when the work really happens, never replayed or made up.
 *
 * did_text is written by code: no user text, no amounts, no model output.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "AgentStep".
 */
export interface AgentStep {
  type: "step";
  seq: number;
  agent: "planner" | "forecaster" | "leak_detective" | "buy_advisor" | "coach" | "checker";
  engine: "code" | "sarvam-105b" | "deepseekv4.1-flash-1214" | "sarvam-prism" | "mayura:v1" | "sarvam-translate:v1";
  status: "started" | "done" | "failed" | "skipped";
  did_text: string;
  ms: number | null;
}
/**
 * SSE event `answer`. Always the last event, exactly one.
 *
 * reply_text comes from code, holds every number and fits SpeechResponse. coach_text is model text without numbers.
 * reduced_reason says why Sarvam's models did not take part; the code answer still stands.
 *
 * This interface was referenced by `Contracts`'s JSON-Schema
 * via the `definition` "AgentAnswer".
 */
export interface AgentAnswer {
  type: "answer";
  answer_id: string;
  kind: "answer" | "clarify" | "refused";
  language: "en-IN" | "hi-IN" | "bn-IN" | "ta-IN" | "te-IN" | "kn-IN" | "ml-IN" | "mr-IN" | "gu-IN" | "pa-IN" | "od-IN";
  reply_text: string;
  coach_text: string | null;
  verify_status: "pass" | "retry_pass" | "fallback";
  reduced_reason: ("SARVAM_UNAVAILABLE" | "SPEND_CAP_REACHED" | "RATE_LIMITED" | "CONSENT_REQUIRED" | "TIMEOUT") | null;
  safe_to_spend: SafeToSpend | null;
  affordability: AffordabilityResponse | null;
  forecast: Forecast | null;
  leaks: LeakList | null;
  waiting_for?: "price" | null;
}
