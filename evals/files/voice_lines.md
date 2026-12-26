# Voice Recording Script (12 Short Lines)

Invented prompts for a human to record (each clip under 10 seconds, quiet room, no real names or accounts).
Machine-readable expectations live in `voice_lines.json`.

| # | ID | Language | Line to read aloud | Expected | Edge case |
|---|---|---|---|---|---|
| 1 | `en_01` | English | "Spent two hundred fifty rupees at Nimbus Mart on groceries today." | Rs 250.00 debit (Nimbus Mart) | Clear single spend |
| 2 | `en_02` | English | "Paid 1.5k for a train ticket yesterday evening." | Rs 1,500.00 debit | Shorthand `1.5k` |
| 3 | `en_03` | English | "Bought coffee for 120 and a notebook for 85." | Rs 120.00 + Rs 85.00 debits | Two spends in one clip |
| 4 | `en_04` | English | "I am thinking of buying headphones for three thousand rupees next week." | No spend (0 drafts) | Hypothetical spend |
| 5 | `hi_01` | Hindi | "आज किराना स्टोर पर ढाई सौ रुपये खर्च हुए।" | Rs 250.00 debit | Hindi `ढाई सौ` |
| 6 | `hi_02` | Hindi | "मैंने दवाइयों के तीन सौ बीस रुपये दिए।" | Rs 320.00 debit | Hindi health spend |
| 7 | `hi_03` | Hindi | "ऑटो का सौ रुपये नहीं, एक सौ बीस रुपये दिया।" | Rs 120.00 debit | Self-correction |
| 8 | `hi_04` | Hindi | "चाय पर पचास रुपये और समोसे पर चालीस रुपये खर्च हुए।" | Rs 50.00 + Rs 40.00 debits | Two spends in Hindi |
| 9 | `hing_01` | Hinglish | "Aaj chai aur snacks ke liye dhai sau rupaye UPI kiya." | Rs 250.00 debit | Code-mix `dhai sau` |
| 10 | `hing_02` | Hinglish | "Metro card recharge karwaya dedh hazaar ka." | Rs 1,500.00 debit | `dedh hazaar` + verb |
| 11 | `hing_03` | Hinglish | "Bike mein petrol bharwaya paanch sau rupaye ka." | Rs 500.00 debit | Verb `bharwaya` |
| 12 | `hing_04` | Hinglish | "Kya main chaar hazaar ke shoes le sakta hoon?" | No spend (0 drafts) | Affordability question |
