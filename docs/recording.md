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

## Architecture talking points

Gemini handles variable layouts and supplier explanations. Decimal calculations and integer paise make comparisons reproducible. The matcher checks verified vendor identity, banking information, prices, ordered quantities, delivered quantities and prior billing. Registration repeats critical checks under a SQLite write lock. Confirmed duplicates are blocked; approximate matches surface evidence for investigation. Extraction failures hold the invoice. Explanation failures use rule-based guidance. Operators create trusted records manually or through a validated atomic CSV batch. For production, add individual identities, segregation of duties, persistent quotas, isolated PDF processing, durable storage and backups.
