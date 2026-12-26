/* Generated from contracts/models.py. Do not edit. Run: python -m contracts.export */

/**
 * Generated from contracts/models.py. Do not edit.
 */
export interface Contracts {
  DemoSession?: DemoSession;
  Profile?: Profile;
  ConsentRequest?: ConsentRequest;
  CaptureNotification?: CaptureNotification;
  CaptureManual?: CaptureManual;
  CaptureVoiceMeta?: CaptureVoiceMeta;
  CaptureImageMeta?: CaptureImageMeta;
  CaptureResult?: CaptureResult;
  CaptureStatus?: CaptureStatus;
  TransactionDetail?: TransactionDetail;
  TransactionList?: TransactionList;
  DraftList?: DraftList;
  DraftConfirm?: DraftConfirm;
  SafeToSpend?: SafeToSpend;
  AffordabilityRequest?: AffordabilityRequest;
  AffordabilityResponse?: AffordabilityResponse;
  SpeechRequest?: SpeechRequest;
  SpeechResponse?: SpeechResponse;
  ErrorResponse?: ErrorResponse;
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
  purpose: "notification_capture" | "sarvam_voice" | "sarvam_image" | "sarvam_statement" | "sarvam_text" | "sarvam_own_voice";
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
export interface AgentStep {
  type: "step";
  seq: number;
  agent: "planner" | "forecaster" | "leak_detective" | "buy_advisor" | "coach" | "checker";
  engine: "code" | "sarvam-105b" | "deepseekv4.1-flash-1214" | "sarvam-prism" | "mayura:v1" | "sarvam-translate:v1";
  status: "started" | "done" | "failed" | "skipped";
  did_text: string;
  ms: number | null;
}
