# Independent development review

The subsequent deployment preparation is documented in the [release verification](release.md). Earlier observations below describe checkpoint efed881.


**Scope.** Local single-workspace accounts payable MVP for PS-1. A PDF yields an auditable payment recommendation. Registration reserves verified invoice quantities and financial balances. An authorized finance approver retains payment authority. All evaluation examples are synthetic.

## Acceptance checklist against the master handover

| Phase | Delivered and verified | Pending or qualification |
| --- | --- | --- |
| 5.1 · Baseline | Clean development-v2 baseline at 3f1652d passed 419 tests. Branch codex/local-ap-workspace preserves that checkpoint. | See file and commit inventory below. |
| 5.2 · UI and export safety | Plain-text rendering, bounded names and display strings, account masking and CSV cell protection have focused tests. | Independent security assessment and exhaustive review of third-party table/download controls remain open. |
| 5.3 · PDF handling | Shared preview and extraction checks cover file size, valid PDF, encryption, repair status, page count, text volume and dimensions. Temporary upload directories are scoped to one run. | Native parsing runs in the server process. Resource isolation and malware scanning remain open. |
| 5.4 · Access | Login precedes initialization. Shared passcode, constant-time comparisons, session token validation on rerun, logout and progressive lockout. Lockouts begin after 5, 3, 2 and 2 failures for 60, 120, 180 and 300 seconds. Success or 15 minutes without failures resets escalation. | Shared identity limits accountability. Lockout affects other users. Multiprocess identity, SSO and roles remain open. Rotation requires the running process to pick up the new environment. |
| 5.5 · Gemini usage | Each provider attempt reserves budget, including retries and fallback. Extraction failure holds payment; explanation failure uses deterministic fallback. Default limit is 100 requests per process per rolling 24 hours. Google Cloud Console showed Gemini API as the sole allowed API on PayGuard-AI-Key. | Restart resets accounting. IP/application restrictions, earlier key revocation and provider billing controls were not verified. |
| 5.6 · Financial rules | Paise arithmetic, rounding bands, cumulative discrepancies, precise header reconciliation, closed POs, inactive vendors, identity/bank mismatch, missing items, invalid dates/values, price changes, prior billings, duplicate variants and resubmissions have regression coverage. | Simplified tax and whole-unit procurement. See individual tests for exact inputs. |
| 6.1 · Vendors | List/search/filter, create, edit permitted contact/business fields, change status, duplicate checks and masked bank display. Historical relationships persist. | Established bank accounts require a separate independent change procedure. |
| 6.2 · Purchase orders | Active-vendor selection, multiple lines, deterministic totals, balance and quantity views, search/filter and audited close. Issued lines and ownership are immutable. | Future amendments would require a versioned authorization workflow. |
| 6.3 · Receipts | Partial/multiple deliveries, PO-item validation, date and quantity checks, duplicate references and serialized over-receipt prevention. | Historical corrections would require an explicit reversal workflow. |
| 6.4 · CSV | Four linked templates cover vendors, order headers, order items and receipts. Preview masks accounts, reports invalid rows, and rolls back trial writes. Confirmation revalidates current DB state. Any invalid record rolls back the batch. | Create-only. Import headers and lines together for a new order. |
| 6.5 · Master audit | Successful changes record entity, identifier, action, timestamp, safe before/after values, result and shared operator in the same transaction. Invoice audit remains available by processing run. | Rolled-back attempts do not produce a permanent change event. SQLite audit is locally editable by a database administrator. |
| 6.6 · Custom business E2E | Test creates a vendor and two-line PO, records partial delivery, prevents excess billing, records the remaining receipt, registers the corrected invoice and blocks a duplicate. It asserts audit, balances and deduplicated exposure. | Provider is stubbed in this particular test. Packaged live runs are separate. |
| 7 · Human review | Queue filters by decision, exception and review state. Operators append notes, log supplier-correction requests, reject submissions and rerun full verification on corrected documents. | Supplier communication is manual. Review actions cannot authorize payment. |
| 8 · Product UI | Overview, processing, history, review, vendors, POs, receipts, import, audit and system pages; live stages; sample selector; marked local rehearsal. Ten pages checked in Chrome at desktop and mobile viewport sizes. | Browser evidence covers tested views and sizes. |
| 9 · Additional samples | 16 demonstrates four-paise rounding; 17 demonstrates unauthorized pricing. Generator, PDFs and regression expectations are included. | Duplicate samples 02 and 15 require prior registration of 01. |
| 10 · QA | 577 individual test outcomes (495 at the preceding handover) and the 17-invoice live matrix accompany this report. Concurrent registration, rollback, recovery, import, custom-data and UI checks are covered. | The historical live scan blocked. A subsequent live recheck reached the expected manual review. Neither registered. See [freeze report](final-audit.md). |
| 11 · Deployment preparation | Local macOS/Python 3.13 startup, dependency check, clean-source tests, synthetic seeding and loopback configuration verified. Deployment guide covers configuration, persistence and smoke checks. | Fresh dependency installation on Linux, hosted cold-start timing and target-host testing remain unverified. |
| 12 · Handover | README, installation guide, timed demo, interview notes, test evidence, live matrix, source inventory and sanitized ZIP. | Candidate recording, hosting and external submission are future owner actions. |

## Database compatibility

SQLite schema version 3 upgrades inside BEGIN IMMEDIATE. The migration checks the existing version, adds missing submission-tracking columns and index, creates the master audit table, checks foreign keys, then commits. A newer schema is rejected. Ten migration tests verify legacy row preservation, default values, supersession foreign key, index, repeatability, version updates, fresh initialization and integrity. Backfill and recovery have separate regression modules. These results establish compatibility with the represented schemas and fixtures. Before migrating a real installation, back up the database and rehearse restoration on a separate copy.

## Review evidence

- [All test cases, status and elapsed seconds](test-results.xml)
- [Expected decisions and observed live outcomes](../sample-results.md)
- [Git checkpoints and change inventory](changes.txt)
- [Setup and deployment preparation](../deployment.md)
- [Five-minute demonstration](../recording.md)
- [Interview notes](../interview.md)
