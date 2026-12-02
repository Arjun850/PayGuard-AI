# Five-minute recording

Use a fresh, dedicated demo database and the existing workspace passcode. Sign in before recording. Choose **Process Invoice → Sample library → Live Gemini**. Rehearsals consume PO balances, so use a separate database file when practising.

| Time | Show and explain |
| --- | --- |
| 0:00–0:30 | “An AP analyst has to decide whether this invoice is eligible for approval. The purchase order tells us what was authorized, and the goods receipt tells us what actually arrived.” |
| 0:30–1:40 | Select 01 and click Analyze Invoice. Show the live stages, the amount and PAYMENT_READY. Open Financial Checks and point to a matched quantity and price. |
| 1:40–2:45 | Run 02. Show BLOCKED, duplicate evidence and the absence of a second registration. Explain why a repeated submission must never increase the payable balance. |
| 2:45–3:45 | Show Review & Exceptions and record a note on the duplicate. Open Audit Logs to show the original decision and subsequent investigation. |
| 3:45–4:35 | Show Overview and the deduplicated exposure. Open Purchase Orders and show how the first invoice consumed the order balance. |
| 4:35–4:55 | “Gemini reads the document. Financial rules and a database transaction determine whether we can register it. A finance approver still authorizes payment.” |

Interview alternatives include a changed bank in 06, partial delivery in 04 and a missing PO in 05. For image-only documents the lack of independent text verification sets a human-review floor.

[Technical interview notes](interview.md)

For the frozen build, start with a fresh synthetic demo database. Use 01 before 02, then show 04 for partial delivery or 06 for a genuine bank discrepancy. Sample 11 illustrates why a matching bank account on a scan still requires review. If the provider is unavailable, label any sample-library rehearsal explicitly as offline. The automated walkthrough verifies the sequence. The candidate still needs to narrate and time the final recording.
