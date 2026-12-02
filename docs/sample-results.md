# Sample verification

Each sample used a fresh seeded SQLite database. Samples 02 and 15 followed sample 01. These local template results exercise real financial checks and registration. The image-only sample uses a supplied transcription. A separate live Gemini pass processed all 17 samples. The live scan produced both EXTRACTION_UNVERIFIED and BANK_MISMATCH. Manual review is the minimum for an unverified scan; the bank mismatch blocks registration.

Expected decisions are the packaged regression expectations. The live campaign reused the original registration for 02 and 15 and isolated the other invoice scenarios. All 17 runs completed. Sixteen matched the expected decision exactly. All 17 matched the expected registration outcome.

| PDF | Expected | Live decision | Registered | Live risk factors |
| --- | --- | --- | --- | --- |
| 01_genuine_invoice.pdf | PAYMENT_READY | PAYMENT_READY | True | None |
| 02_duplicate_invoice.pdf | BLOCKED | BLOCKED | False | DUPLICATE_INVOICE, OVERBILLING, NO_GOODS_RECEIVED |
| 03_overbilling.pdf | BLOCKED | BLOCKED | False | OVERBILLING, PARTIAL_DELIVERY |
| 04_partial_delivery.pdf | MANUAL_REVIEW | MANUAL_REVIEW | False | PARTIAL_DELIVERY |
| 05_missing_po.pdf | MANUAL_REVIEW | MANUAL_REVIEW | False | MISSING_PO |
| 06_changed_bank.pdf | BLOCKED | BLOCKED | False | BANK_MISMATCH |
| 07_incorrect_tax.pdf | ON_HOLD | ON_HOLD | False | VALIDATION_ERROR |
| 08_unknown_vendor.pdf | ON_HOLD | ON_HOLD | False | UNKNOWN_VENDOR |
| 09_valid_partial_invoice.pdf | PAYMENT_READY | PAYMENT_READY | True | None |
| 10_no_goods_received.pdf | ON_HOLD | ON_HOLD | False | NO_GOODS_RECEIVED |
| 11_scanned_invoice.pdf | MANUAL_REVIEW | BLOCKED | False | BANK_MISMATCH, EXTRACTION_UNVERIFIED |
| 12_multipage_invoice.pdf | PAYMENT_READY | PAYMENT_READY | True | None |
| 13_bundled_invoice.pdf | BLOCKED | BLOCKED | False | VALIDATION_ERROR, PRICE_MISMATCH |
| 14_prompt_injection.pdf | BLOCKED | BLOCKED | False | BANK_MISMATCH |
| 15_modified_duplicate.pdf | BLOCKED | BLOCKED | False | POTENTIAL_DUPLICATE, OVERBILLING, NO_GOODS_RECEIVED |
| 16_minor_rounding.pdf | PAYMENT_READY | PAYMENT_READY | True | None |
| 17_unauthorized_price.pdf | ON_HOLD | ON_HOLD | False | PRICE_MISMATCH |

## Freeze recheck with live Gemini

Five synthetic samples were selected for a second run. Sample 01 registered as PAYMENT_READY. Sample 02 was BLOCKED after 01. Sample 04 reached MANUAL_REVIEW for partial delivery. Sample 06 was BLOCKED for BANK_MISMATCH. Sample 11 reached MANUAL_REVIEW for EXTRACTION_UNVERIFIED with no bank mismatch. Only 01 registered. These five observations supplement the historical 17-row campaign above.
