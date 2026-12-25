package `in`.bachatbol.parser

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class NotificationParserTest {

    private val devId = "00000000-0000-4000-8000-000000000001"
    private val smsPkg = "com.google.android.apps.messaging"
    private val bankPkg = "com.snapwork.hdfc"
    private val upiPkg = "com.phonepe.app"
    private val t0 = 1766720700000L // 2025-12-26T09:15:00+05:30

    @Test
    fun `parses HDFC SMS debit with Avl Bal and emits valid 21-field contract JSON`() {
        val parsed = NotificationParser.parse(
            packageName = smsPkg,
            title = "AD-HDFCBK",
            text = "Rs.250.00 debited",
            bigText = "Rs.250.00 debited from A/c **1234 on 26-12-25 to VPA chai@okicici. UPI Ref 635912345678. Avl Bal Rs.12,400.50",
            eventTimeMs = t0
        )
        assertNotNull(parsed)
        parsed!!
        assertEquals(SourceKind.SMS_APP, parsed.sourceKind)
        assertEquals(TxnType.SPEND, parsed.txnType)
        assertEquals(Direction.DEBIT, parsed.direction)
        assertEquals(TxnStatus.SUCCESS, parsed.status)
        assertEquals(25000L, parsed.amountPaise)
        assertEquals("INR", parsed.currency)
        assertNull(parsed.originalAmountMinor)
        assertNull(parsed.originalCurrency)
        assertEquals("chai@okicici", parsed.merchantRaw)
        assertEquals("635912345678", parsed.refId)
        assertEquals("1234", parsed.accountLast4)
        assertEquals(1240050L, parsed.balancePaise)
        assertNotNull(parsed.balanceAsOf)
        assertTrue(parsed.fingerprint.startsWith("hmac-sha256:"))

        val json = JSONObject(parsed.toContractJson(devId))
        assertEquals(21, json.length())
        assertEquals(devId, json.getString("device_id"))
        assertEquals("spend", json.getString("txn_type"))
        assertEquals("debit", json.getString("direction"))
        assertEquals("success", json.getString("status"))
        assertEquals(25000L, json.getLong("amount_paise"))
        assertTrue(json.isNull("original_currency"))
        assertTrue(json.isNull("original_amount_minor"))
    }

    @Test
    fun `parses lakh commas and UPI info merchant`() {
        val parsed = NotificationParser.parse(
            packageName = smsPkg,
            title = "VK-ICICIB",
            text = "Acct XX9876 debited with INR 1,25,000.00; Info: UPI/635998765432/RENT",
            bigText = null,
            eventTimeMs = t0
        )!!
        assertEquals(12500000L, parsed.amountPaise)
        assertEquals("9876", parsed.accountLast4)
        assertEquals("635998765432", parsed.refId)
        assertEquals("RENT", parsed.merchantRaw)
    }

    @Test
    fun `ignores OTP, Android 15 redacted, collect, autopay, balance-only, loan ad, personal scam, unknown pkg`() {
        val cases = listOf(
            // OTP
            Triple(smsPkg, "AD-HDFCBK", "482910 is your OTP for UPI txn of Rs 500"),
            // Android 15 redacted
            Triple(smsPkg, "SMS", "Sensitive notification content hidden"),
            // Collect request
            Triple(upiPkg, "Google Pay", "Swiggy requested Rs.349.00. Pay now?"),
            // Autopay notice
            Triple(upiPkg, "PhonePe", "Autopay of Rs.199 scheduled for Spotify tomorrow"),
            // Balance-only alert
            Triple(smsPkg, "AX-AXISBK", "Avl Bal in A/c XX4321 is INR 8,210.00"),
            // Loan ad
            Triple(smsPkg, "AD-HDFCBK", "Congrats! Pre-approved loan of Rs 2,00,000"),
            // Personal phone + phishing link scam
            Triple(smsPkg, "+919876543210", "Rs 5,000.00 credited to your GPay! Click bit.ly/claim"),
            // Non-allowlisted app
            Triple("com.whatsapp", "Mom", "Sent Rs 500 to you")
        )
        for ((pkg, title, body) in cases) {
            assertNull("Expected null for $title: $body", NotificationParser.parse(pkg, title, body, null, t0))
        }
        // Group summary dropped
        assertNull(NotificationParser.parse(upiPkg, "PhonePe", "Rs 200 paid", null, t0, isGroupSummary = true))
    }

    @Test
    fun `failed and reversed alerts upload as status updates`() {
        val failed = NotificationParser.parse(
            packageName = smsPkg,
            title = "AD-SBIUPI",
            text = "Rs.1,500.00 UPI txn FAILED. Ref 635900001111",
            bigText = null,
            eventTimeMs = t0
        )!!
        assertEquals(TxnStatus.FAILED, failed.status)
        assertEquals(150000L, failed.amountPaise)
        assertEquals("635900001111", failed.refId)

        val reversed = NotificationParser.parse(
            packageName = smsPkg,
            title = "AD-HDFCBK",
            text = "Rs.250.00 debited UPI Ref 635912345678 REVERSED",
            bigText = null,
            eventTimeMs = t0 + 5000
        )!!
        assertEquals(TxnStatus.REVERSED, reversed.status)
    }

    @Test
    fun `refund, cashback, salary, atm, card bill, wallet topup, emi, foreign currency`() {
        val refund = NotificationParser.parse(smsPkg, "JK-KOTAKB", "Rs.450.00 credited A/c XX1122 (UPI Refund 635922223333)", null, t0)!!
        assertEquals(TxnType.REFUND, refund.txnType)
        assertEquals(Direction.CREDIT, refund.direction)

        val cashback = NotificationParser.parse(upiPkg, "PhonePe", "Received Rs.25.00 cashback from PhonePe", null, t0)!!
        assertEquals(TxnType.CASHBACK, cashback.txnType)
        assertEquals(Direction.CREDIT, cashback.direction)

        val salary = NotificationParser.parse(bankPkg, "HDFC Bank", "Rs.60,000.00 credited to A/c XX1234 towards Salary", null, t0)!!
        assertEquals(TxnType.INCOME, salary.txnType)
        assertEquals(Direction.CREDIT, salary.direction)

        val atm = NotificationParser.parse(smsPkg, "AD-HDFCBK", "A/c **1234 debited Rs.5,000.00 ATM WDL", null, t0)!!
        assertEquals(TxnType.ATM, atm.txnType)

        val cardBill = NotificationParser.parse(bankPkg, "HDFC Bank", "Paid Rs.12,000.00 towards Credit Card XX5566", null, t0)!!
        assertEquals(TxnType.CARD_BILL, cardBill.txnType)

        val wallet = NotificationParser.parse(upiPkg, "Paytm", "Rs.500.00 paid for wallet top-up", null, t0)!!
        assertEquals(TxnType.WALLET_TOPUP, wallet.txnType)

        val emi = NotificationParser.parse(smsPkg, "AD-HDFCBK", "A/c **1234 debited Rs.3,499.00 for EMI", null, t0)!!
        assertEquals(TxnType.EMI, emi.txnType)

        val fx = NotificationParser.parse(bankPkg, "HDFC Bank", "USD 12.00 spent on Card XX7788 at OPENAI", null, t0)!!
        assertNull(fx.amountPaise)
        assertEquals(1200L, fx.originalAmountMinor)
        assertEquals("USD", fx.originalCurrency)
        assertEquals("INR", fx.currency)
        assertEquals(0.60, fx.confidence, 0.001)
    }

    @Test
    fun `repost with changed key and equal original time has same fingerprint vs two distinct times`() {
        val r1 = NotificationParser.parse(smsPkg, "AD-HDFCBK", "Rs.250.00 debited to chai@okicici", null, eventTimeMs = t0, postedAtMs = t0)!!
        val r2 = NotificationParser.parse(smsPkg, "AD-HDFCBK", "Rs.250.00 debited to chai@okicici", null, eventTimeMs = t0, postedAtMs = t0 + 15000)!!
        assertEquals(r1.fingerprint, r2.fingerprint)
        assertEquals(r1.eventTime, r2.eventTime)

        val d1 = NotificationParser.parse(smsPkg, "AD-HDFCBK", "Rs.250.00 debited to chai@okicici", null, eventTimeMs = t0, postedAtMs = t0)!!
        val d2 = NotificationParser.parse(smsPkg, "AD-HDFCBK", "Rs.250.00 debited to chai@okicici", null, eventTimeMs = t0 + 120000, postedAtMs = t0 + 120000)!!
        assertEquals(d1.fingerprint, d2.fingerprint)
        assertNotEquals(d1.eventTime, d2.eventTime)
    }
}
