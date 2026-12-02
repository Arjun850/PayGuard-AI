# Technical interview notes


Gemini handles variable layouts and supplier explanations. Decimal calculations and integer paise make comparisons reproducible. The matcher checks verified vendor identity, banking information, prices, ordered quantities, delivered quantities and prior billing. Registration repeats critical checks under a SQLite write lock. Confirmed duplicates are blocked; approximate matches surface evidence for investigation. Extraction failures hold the invoice. Explanation failures use rule-based guidance. Operators create trusted records manually or through a validated atomic CSV batch. For production, add individual identities, segregation of duties, persistent quotas, isolated PDF processing, durable storage and backups.

## Questions to rehearse

**What does a clean run prove?** The extracted invoice passed the configured checks against the current vendor, order, receipt and billing records. Registration updates the balance available to future runs.

**Why compare quantities as well as the order amount?** A supplier can invoice within the overall PO value before the goods arrive. Compare current quantity with received quantity less prior eligible billings, item by item.

**What happens if two sessions submit the same invoice?** Matching alone is insufficient. The registration transaction rechecks current state under a write lock and database uniqueness constraints protect invoice identity and file hash.

**How would a new business use the tool?** Register its vendor, issue a multi-line PO and enter deliveries, either manually or using a confirmed CSV batch. The integration test demonstrates a corrected submission using this path.

**What surprised you in live testing?** The scanned sample reached manual review with known fields. Live extraction also reported a bank mismatch, which raised the decision to blocked. Neither run registered a payable.

See [interviewer challenges and observed outcomes](../INTERVIEW_EDGE_CASES.md) for the final split-billing, scan, concurrency, advisory text and review cases. A payment-ready decision creates a local register entry. Payment execution stays with the finance approver.
