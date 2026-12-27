# Call my coach

A spoken call with a Sarvam voice agent. The code is ready and off by default (`NEXT_PUBLIC_CALL_COACH`).

## How a call works
1. The person allows it. `POST /calls` holds ₹10.50 of the daily limit and returns the agent's IDs and a pass.
2. The browser asks our server for the call's address. The server adds the Voice Agents key; the browser never gets it.
3. The browser talks to Sarvam directly and hands the agent the pass as the variable `call_pass`.
4. The agent's tools call our server with the pass. Code answers in one sentence, in the call's language. The pass can only read, works for one call, and stops when the call ends or after 3 minutes 15 seconds.
5. The screen shows the exact sentences the agent was given, and the price it heard.

## Settings in the Sarvam dashboard
Max call length: 3 minutes. Text variable: `call_pass`, with an empty default.

| Tool | Method and path | Body |
|---|---|---|
| Safe to spend | GET `/call-tools/safe-to-spend` | |
| Can I buy it | POST `/call-tools/purchase` | `{"item": …, "price": rupees}` |
| Money leaks | GET `/call-tools/leaks` | |

Every tool sends two headers, `X-Call-Pass` with the variable `call_pass` and `X-Call-Language` with the variable `language_name`, and reads `message` from the answer. Tools need our public HTTPS address; Sarvam refuses internal ones. Commit the agent after a change and put the new number in `VOICE_AGENT_VERSION`.
