# Local implementation and verification

The subsequent deployment preparation is documented in the [release verification](docs/review/release.md). Earlier observations below describe checkpoint efed881.


Baseline commit 3f1652d on development-v2 passed 419 tests. The local implementation is on codex/local-ap-workspace. The independent handover passed 495 tests. The December 2 freeze passed 577 tests with five PyMuPDF binding deprecation warnings. Python compilation, dependency consistency and Git whitespace checks passed.

| Workstream | Result |
| --- | --- |
| Trusted vendors, immutable orders, partial receipts and audit history | Implemented. Tests cover restrictions, balances, concurrent receipt writes and the corrected multi-line custom workflow. |
| Four related CSV templates | Preview, row errors, confirmation, transactional creation, rollback and stale preview revalidation tested. |
| Exception investigation | Corrections, notes and rejection append to the audit trail. Financial checks run again on resubmission. |
| Security | Shared PDF boundaries for preview and processing, masked report output, safe filenames and CSV export, shared lockout, logout and API budget tested across the suite. |
| Local sample verification | 17 PDF decisions matched regression expectations. See docs/sample-results.md. |
| Real Gemini | Fresh synthetic 01 registered as PAYMENT_READY. Subsequent 02 was BLOCKED without registration. All 17 samples were also exercised with live Gemini. The stricter live scan outcome is documented in docs/sample-results.md. |
| UI | Streamlit AppTest signed in, traversed every sidebar destination and processed 01 through the sample UI. Master page tests include form submission. |
| Runtime | Started on macOS, loopback only. Chrome navigation and layout checked on all ten workspace pages at 1440×900 and 390×844 using an isolated synthetic database. Linux runtime and target-host testing remain unverified. |
| Owner follow-up | Actual recording, external deployment, identity controls, provider-side quota and credential administration. |

## Changed files

- .streamlit/config.toml
- DEVELOPMENT_STATUS.md
- README.md
- app.py
- backend/business_import.py
- backend/database.py
- backend/display_safety.py
- backend/document_reader.py
- backend/exception_handler.py
- backend/extraction.py
- backend/master_data.py
- backend/migrations.py
- backend/models.py
- backend/pipeline.py
- backend/rehearsal.py
- backend/rehearsal_samples.sha256
- backend/review.py
- docs/deployment.md
- docs/recording.md
- docs/sample-results.md
- sample_invoices/16_minor_rounding.pdf
- sample_invoices/17_unauthorized_price.pdf
- scripts/export_project.sh
- scripts/generate_financial_samples.py
- tests/test_business_import.py
- tests/test_business_ui.py
- tests/test_display_boundaries.py
- tests/test_master_data.py
- tests/test_migrations.py
- tests/test_packaged_samples.py
- tests/test_review.py
- ui/business.py
- ui/review.py
- ui/style.py

## Freeze review

Reviewed the scan against independent OCR and its seeded vendor. Corrected procurement unit parsing, failure diagnostics, source-grounding gaps and large-number display. Generated a new two-line procurement workflow and unfamiliar synthetic statements. The final review and case register record coverage and residual risks.
