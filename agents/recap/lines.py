"""Recap lines. Templates contain no digits and no rupee mark. Code fills the fields."""

LINES = {
    "en-IN": {
        "open": "Here is your money recap for this month so far.",
        "spent": "From {start} to {end}, you spent {amount}.",
        "last": "By this day last month, that was {amount}.",
        "finding": "{finding}",
        "leaks": "The leaks found so far cost {amount} a year.",
        "leak": "{finding}",
        "no_leaks": "No money leaks showed up in the payments checked.",
        "leaks_wait": "There are not enough payments yet to look for leaks.",
        "low": "The lowest point ahead is {amount}, on {date}.",
        "runs_out": "Your money may run out on {date}.",
        "need_forecast": "{message}",
        "close": "That is this month so far. Nothing here moves money.",
    },
    "hi-IN": {
        "open": "यह इस महीने अब तक के पैसे का हिसाब है।",
        "spent": "{start} से {end} तक आपने {amount} खर्च किए।",
        "last": "पिछले महीने इसी दिन तक यह {amount} था।",
        "finding": "{finding}",
        "leaks": "अब तक मिले रिसाव साल में {amount} के हैं।",
        "leak": "{finding}",
        "no_leaks": "जाँचे गए भुगतानों में पैसे का कोई रिसाव नहीं मिला।",
        "leaks_wait": "रिसाव देखने के लिए अभी पर्याप्त भुगतान नहीं हैं।",
        "low": "आगे सबसे कम {amount} बचेंगे, {date} को।",
        "runs_out": "{date} को आपके पैसे खत्म हो सकते हैं।",
        "need_forecast": "{message}",
        "close": "यही इस महीने अब तक का हिसाब है। यह सिर्फ़ हिसाब है, इससे कोई पैसा नहीं कटता।",
    },
}

MONTHS = {
    "en-IN": [
        "January", "February", "March", "April", "May", "June",
        "July", "August", "September", "October", "November", "December",
    ],
    "hi-IN": [
        "जनवरी", "फरवरी", "मार्च", "अप्रैल", "मई", "जून",
        "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर",
    ],
}
