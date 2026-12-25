package `in`.bachatbol.parser

import java.math.BigDecimal
import java.nio.charset.StandardCharsets
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

enum class SourceKind(val wire: String) {
    UPI_APP("upi_app"),
    BANK_APP("bank_app"),
    SMS_APP("sms_app")
}

enum class TxnType(val wire: String) {
    SPEND("spend"),
    REFUND("refund"),
    CASHBACK("cashback"),
    INCOME("income"),
    SELF_TRANSFER("self_transfer"),
    ATM("atm"),
    WALLET_TOPUP("wallet_topup"),
    CARD_BILL("card_bill"),
    EMI("emi"),
    LENDING("lending"),
    UNKNOWN("unknown")
}

enum class Direction(val wire: String) {
    DEBIT("debit"),
    CREDIT("credit")
}

enum class TxnStatus(val wire: String) {
    SUCCESS("success"),
    PENDING("pending"),
    FAILED("failed"),
    REVERSED("reversed")
}

data class ParsedCapture(
    val sourceApp: String,
    val sourceKind: SourceKind,
    val sender: String?,
    val txnType: TxnType,
    val direction: Direction,
    val status: TxnStatus,
    val amountPaise: Long?,
    val currency: String = "INR",
    val originalAmountMinor: Long? = null,
    val originalCurrency: String? = null,
    val merchantRaw: String? = null,
    val refId: String? = null,
    val accountLast4: String? = null,
    val balancePaise: Long? = null,
    val balanceAsOf: String? = null,
    val eventTime: String,
    val postedAt: String,
    val fingerprint: String,
    val parserVersion: String = "1",
    val confidence: Double
) {
    fun toContractJson(deviceId: String): String {
        fun q(v: String?): String = if (v == null) "null" else buildString {
            append('"')
            for (ch in v) {
                when (ch) {
                    '"' -> append("\\\"")
                    '\\' -> append("\\\\")
                    '\n' -> append("\\n")
                    '\r' -> append("\\r")
                    '\t' -> append("\\t")
                    else -> append(ch)
                }
            }
            append('"')
        }

        return buildString {
            append('{')
            append("\"device_id\":").append(q(deviceId)).append(',')
            append("\"source_app\":").append(q(sourceApp)).append(',')
            append("\"source_kind\":").append(q(sourceKind.wire)).append(',')
            append("\"sender\":").append(q(sender)).append(',')
            append("\"txn_type\":").append(q(txnType.wire)).append(',')
            append("\"direction\":").append(q(direction.wire)).append(',')
            append("\"status\":").append(q(status.wire)).append(',')
            append("\"amount_paise\":").append(amountPaise?.toString() ?: "null").append(',')
            append("\"currency\":").append(q(currency)).append(',')
            append("\"original_amount_minor\":").append(originalAmountMinor?.toString() ?: "null").append(',')
            append("\"original_currency\":").append(q(originalCurrency)).append(',')
            append("\"merchant_raw\":").append(q(merchantRaw)).append(',')
            append("\"ref_id\":").append(q(refId)).append(',')
            append("\"account_last4\":").append(q(accountLast4)).append(',')
            append("\"balance_paise\":").append(balancePaise?.toString() ?: "null").append(',')
            append("\"balance_as_of\":").append(q(balanceAsOf)).append(',')
            append("\"event_time\":").append(q(eventTime)).append(',')
            append("\"posted_at\":").append(q(postedAt)).append(',')
            append("\"fingerprint\":").append(q(fingerprint)).append(',')
            append("\"parser_version\":").append(q(parserVersion)).append(',')
            append("\"confidence\":").append(confidence)
            append('}')
        }
    }
}

object NotificationParser {
    val ALLOWLIST: Map<String, SourceKind> = mapOf(
        "com.google.android.apps.nbu.paisa.user" to SourceKind.UPI_APP,
        "com.phonepe.app" to SourceKind.UPI_APP,
        "net.one97.paytm" to SourceKind.UPI_APP,
        "in.org.npci.upiapp" to SourceKind.UPI_APP,
        "in.amazon.mShop.android.shopping" to SourceKind.UPI_APP,
        "com.google.android.apps.messaging" to SourceKind.SMS_APP,
        "com.samsung.android.messaging" to SourceKind.SMS_APP,
        "com.android.mms" to SourceKind.SMS_APP,
        "com.snapwork.hdfc" to SourceKind.BANK_APP,
        "com.csam.icici.bank.imobile" to SourceKind.BANK_APP,
        "com.sbi.lotusintouch" to SourceKind.BANK_APP,
        "com.axis.mobile" to SourceKind.BANK_APP,
        "com.msf.kbank.mobile" to SourceKind.BANK_APP
    )

    private val IST_ZONE: ZoneId = ZoneId.of("Asia/Kolkata")
    private val IST_ISO: DateTimeFormatter =
        DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss'+05:30'").withZone(IST_ZONE)

    private val DLT_SENDER_REGEX = Regex("""^[A-Z]{2}-[A-Z0-9]{4,9}$""")
    private val PERSONAL_PHONE_REGEX = Regex("""^(?:\+?\d{10,15}|\d{10,12})$""")
    private val URL_REGEX = Regex("""(?i)(?:https?://|bit\.ly/|tinyurl\.com/|wa\.me/)""")
    private val OTP_REGEX = Regex("""(?i)\b(?:otp|one\s+time\s+password|verification\s+code)\b""")
    private val COLLECT_REGEX = Regex("""(?i)\b(?:requested|collect\s+request|pay\s+now\?|has\s+requested)\b""")
    private val AUTOPAY_NOTICE_REGEX = Regex("""(?i)\b(?:scheduled\s+for|upcoming\s+autopay|will\s+be\s+debited|mandate\s+created)\b""")
    private val PROMO_REGEX = Regex("""(?i)\b(?:pre-?approved|congrats|congratulations|apply\s+now|loan\s+offer|win\s+up\s+to)\b""")

    private val BALANCE_CLAUSE_REGEX =
        Regex("""(?i)(?:avl\.?\s*bal(?:ance)?|available\s+bal(?:ance)?|a/c\s*bal)\b.{0,35}?(?:rs\.?|inr|₹)\s*([\d,]+(?:\.\d{1,2})?)""")

    private val INR_AMOUNT_REGEX =
        Regex("""(?i)(?:₹|rs\.?|inr)\s*([\d,]+(?:\.\d{1,2})?)""")

    private val FOREIGN_AMOUNT_REGEX =
        Regex("""(?i)\b(USD|EUR|GBP|AED|SGD|CAD|AUD)\s*([\d,]+(?:\.\d{1,2})?)""")

    private val REF_ID_REGEX =
        Regex("""(?i)(?:upi\s*(?:ref|rrn|utr)|ref(?:\s*no\.?)?|utr|rrn|upi/)[:/\s#-]*([0-9]{12})\b""")

    private val ACCOUNT_LAST4_REGEX =
        Regex("""(?i)(?:a/c|acct|account|card)\s*(?:no\.?\s*)?(?:xx|\*{2,}|x{2,})?([0-9]{4})\b""")

    private val VPA_REGEX = Regex("""([a-zA-Z0-9._-]+@[a-zA-Z0-9._-]+)""")
    private val UPI_INFO_REGEX = Regex("""(?i)\bUPI/[0-9]{12}/([A-Za-z0-9 &._@-]{2,40})""")
    private val MERCHANT_TO_AT_REGEX =
        Regex("""(?i)\b(?:to|at|towards)\s+([A-Za-z0-9 &._@-]{2,40})""")

    fun formatIst(epochMs: Long): String = IST_ISO.format(Instant.ofEpochMilli(epochMs))

    fun hmacFingerprint(secretKey: ByteArray, data: String): String {
        val mac = Mac.getInstance("HmacSHA256")
        mac.init(SecretKeySpec(secretKey, "HmacSHA256"))
        val digest = mac.doFinal(data.toByteArray(StandardCharsets.UTF_8))
        val hex = digest.joinToString("") { "%02x".format(it) }
        return "hmac-sha256:$hex"
    }

    fun parse(
        packageName: String,
        title: String?,
        text: String?,
        bigText: String?,
        postTimeMs: Long,
        nowMs: Long = postTimeMs,
        isGroupSummary: Boolean = false,
        isSensitiveContent: Boolean = false,
        sbnKey: String = "",
        hmacSecret: ByteArray = "bachatbol-default-dev-key".toByteArray(StandardCharsets.UTF_8)
    ): ParsedCapture? {
        val sourceKind = ALLOWLIST[packageName] ?: return null
        if (isGroupSummary) return null

        val primaryText = (bigText?.takeIf { it.isNotBlank() } ?: text)?.trim().orEmpty()
        val senderTrimmed = title?.trim()?.takeIf { it.isNotBlank() }
        val combined = listOfNotNull(senderTrimmed, primaryText.takeIf { it.isNotBlank() })
            .joinToString(" ")
            .trim()

        if (combined.isBlank()) return null
        if (isSensitiveContent || combined.contains("Sensitive notification content hidden", ignoreCase = true)) {
            return null
        }

        // Anti-spoof: drop personal phone numbers and phishing URLs
        if (senderTrimmed != null && PERSONAL_PHONE_REGEX.matches(senderTrimmed.replace(" ", ""))) {
            return null
        }
        if (URL_REGEX.containsMatchIn(combined)) return null

        // Drop non-spending/non-ledger notices
        if (OTP_REGEX.containsMatchIn(combined)) return null
        if (COLLECT_REGEX.containsMatchIn(combined)) return null
        if (AUTOPAY_NOTICE_REGEX.containsMatchIn(combined)) return null
        if (PROMO_REGEX.containsMatchIn(combined)) return null

        val isTrustedBankSender = sourceKind == SourceKind.BANK_APP ||
            (sourceKind == SourceKind.SMS_APP && senderTrimmed != null && DLT_SENDER_REGEX.matches(senderTrimmed))

        // Extract balance only from trusted bank senders, then strip Avl Bal clause before txn regex
        var balancePaise: Long? = null
        var balanceAsOf: String? = null
        val balMatch = BALANCE_CLAUSE_REGEX.find(combined)
        if (balMatch != null && isTrustedBankSender) {
            balancePaise = toMinorUnits(balMatch.groupValues[1])
            balanceAsOf = formatIst(postTimeMs)
        }
        val stripped = BALANCE_CLAUSE_REGEX.replace(combined, " ")

        val inrMatch = INR_AMOUNT_REGEX.find(stripped)
        val foreignMatch = if (inrMatch == null) FOREIGN_AMOUNT_REGEX.find(stripped) else null
        if (inrMatch == null && foreignMatch == null) {
            // Balance-only or non-monetary notification
            return null
        }

        val amountPaise: Long?
        val originalAmountMinor: Long?
        val originalCurrency: String?
        if (inrMatch != null) {
            val minor = toMinorUnits(inrMatch.groupValues[1]) ?: return null
            if (minor <= 0L) return null
            amountPaise = minor
            originalAmountMinor = null
            originalCurrency = null
        } else {
            val cur = foreignMatch!!.groupValues[1].uppercase()
            val minor = toMinorUnits(foreignMatch.groupValues[2]) ?: return null
            if (minor <= 0L) return null
            amountPaise = null
            originalAmountMinor = minor
            originalCurrency = cur
        }

        val status = when {
            Regex("""(?i)\b(?:failed|declined|unsuccessful)\b""").containsMatchIn(stripped) -> TxnStatus.FAILED
            Regex("""(?i)\breversed\b""").containsMatchIn(stripped) -> TxnStatus.REVERSED
            Regex("""(?i)\bpending\b""").containsMatchIn(stripped) -> TxnStatus.PENDING
            else -> TxnStatus.SUCCESS
        }

        val (txnType, direction) = classifyTypeAndDirection(stripped) ?: return null

        val refId = REF_ID_REGEX.find(stripped)?.groupValues?.get(1)
        val accountLast4 = ACCOUNT_LAST4_REGEX.find(stripped)?.groupValues?.get(1)
        val merchantRaw = extractMerchant(stripped)

        var confidence = when {
            originalCurrency != null -> 0.60
            isTrustedBankSender && refId != null -> 0.96
            isTrustedBankSender -> 0.85
            refId != null -> 0.82
            else -> 0.65
        }
        if (merchantRaw == null && confidence > 0.75) {
            confidence = 0.75
        }

        val fp = hmacFingerprint(hmacSecret, "$packageName|$sbnKey|$postTimeMs|$combined")

        return ParsedCapture(
            sourceApp = packageName,
            sourceKind = sourceKind,
            sender = senderTrimmed?.take(200),
            txnType = txnType,
            direction = direction,
            status = status,
            amountPaise = amountPaise,
            currency = "INR",
            originalAmountMinor = originalAmountMinor,
            originalCurrency = originalCurrency,
            merchantRaw = merchantRaw?.take(200),
            refId = refId,
            accountLast4 = accountLast4,
            balancePaise = balancePaise,
            balanceAsOf = balanceAsOf,
            eventTime = formatIst(postTimeMs),
            postedAt = formatIst(nowMs),
            fingerprint = fp,
            parserVersion = "1",
            confidence = confidence
        )
    }

    private fun classifyTypeAndDirection(text: String): Pair<TxnType, Direction>? {
        return when {
            Regex("""(?i)\brefund\b""").containsMatchIn(text) -> TxnType.REFUND to Direction.CREDIT
            Regex("""(?i)\bcashback\b""").containsMatchIn(text) -> TxnType.CASHBACK to Direction.CREDIT
            Regex("""(?i)\bsalary\b""").containsMatchIn(text) -> TxnType.INCOME to Direction.CREDIT
            Regex("""(?i)\b(?:atm\s*wdl|atm\s*withdrawal|cash\s*withdrawn)\b""").containsMatchIn(text) ->
                TxnType.ATM to Direction.DEBIT
            Regex("""(?i)\bcredit\s*card\b""").containsMatchIn(text) &&
                Regex("""(?i)\b(?:paid|payment|towards)\b""").containsMatchIn(text) ->
                TxnType.CARD_BILL to Direction.DEBIT
            Regex("""(?i)\bwallet\b""").containsMatchIn(text) &&
                Regex("""(?i)\b(?:top-?up|added|loaded)\b""").containsMatchIn(text) ->
                TxnType.WALLET_TOPUP to Direction.DEBIT
            Regex("""(?i)\bemi\b""").containsMatchIn(text) -> TxnType.EMI to Direction.DEBIT
            Regex("""(?i)\bself\s*transfer\b""").containsMatchIn(text) ->
                TxnType.SELF_TRANSFER to Direction.DEBIT
            Regex("""(?i)\b(?:credited|received|deposited)\b""").containsMatchIn(text) ->
                TxnType.INCOME to Direction.CREDIT
            Regex("""(?i)\b(?:debited|spent|paid|sent|withdrawn|wdl|txn)\b""").containsMatchIn(text) ->
                TxnType.SPEND to Direction.DEBIT
            else -> null
        }
    }

    private fun extractMerchant(text: String): String? {
        VPA_REGEX.find(text)?.let {
            return it.groupValues[1].trim().trimEnd('.', ',', ';')
        }
        UPI_INFO_REGEX.find(text)?.let {
            return it.groupValues[1].trim().trimEnd('.', ',', ';')
        }
        val m = MERCHANT_TO_AT_REGEX.find(text)?.groupValues?.get(1)?.trim()
        if (!m.isNullOrBlank()) {
            return m.split(Regex("""[.;,\n]""")).first().trim().takeIf { it.isNotBlank() }
        }
        if (Regex("""(?i)\batm\s*wdl\b""").containsMatchIn(text)) return "ATM WDL"
        return null
    }

    private fun toMinorUnits(raw: String): Long? {
        val cleaned = raw.replace(",", "").trim()
        val bd = runCatching { BigDecimal(cleaned) }.getOrNull() ?: return null
        return bd.movePointRight(2).toLong()
    }
}
