# Sample verification

Each sample used a fresh seeded SQLite database. Samples 02 and 15 followed sample 01. These local template results exercise real financial checks and registration. The image-only sample uses a supplied transcription. A separate live Gemini pass processed all 17 samples. The live scan produced both EXTRACTION_UNVERIFIED and BANK_MISMATCH. Manual review is the minimum for an unverified scan; the bank mismatch blocks registration.

| PDF | Local rehearsal | Live Gemini | Registered in both runs |
| --- | --- | --- | --- |
| 01_genuine_invoice.pdf | PAYMENT_READY | PAYMENT_READY | True |
| 02_duplicate_invoice.pdf | BLOCKED | BLOCKED | False |
| 03_overbilling.pdf | BLOCKED | BLOCKED | False |
| 04_partial_delivery.pdf | MANUAL_REVIEW | MANUAL_REVIEW | False |
| 05_missing_po.pdf | MANUAL_REVIEW | MANUAL_REVIEW | False |
| 06_changed_bank.pdf | BLOCKED | BLOCKED | False |
| 07_incorrect_tax.pdf | ON_HOLD | ON_HOLD | False |
| 08_unknown_vendor.pdf | ON_HOLD | ON_HOLD | False |
| 09_valid_partial_invoice.pdf | PAYMENT_READY | PAYMENT_READY | True |
| 10_no_goods_received.pdf | ON_HOLD | ON_HOLD | False |
| 11_scanned_invoice.pdf | MANUAL_REVIEW | BLOCKED | False |
| 12_multipage_invoice.pdf | PAYMENT_READY | PAYMENT_READY | True |
| 13_bundled_invoice.pdf | BLOCKED | BLOCKED | False |
| 14_prompt_injection.pdf | BLOCKED | BLOCKED | False |
| 15_modified_duplicate.pdf | BLOCKED | BLOCKED | False |
| 16_minor_rounding.pdf | PAYMENT_READY | PAYMENT_READY | True |
| 17_unauthorized_price.pdf | ON_HOLD | ON_HOLD | False |
