# PayGuard AI

A local accounts payable workspace for invoice verification, procurement records and exception review.

- [Community Cloud setup and exact secrets](docs/deployment.md)
- [Final release checks](docs/review/release.md)
- [Previous frozen audit, test evidence and known limitations](docs/review/final-audit.md)
- [Local startup and configuration](docs/deployment.md)
- [Five-minute recording and interview notes](docs/recording.md)
- [Verified sample decisions](docs/sample-results.md)
- [Implementation and verification status](DEVELOPMENT_STATUS.md)

The workspace supports audited vendor maintenance, immutable issued purchase orders, partial receipts and transactional CSV imports. Master data changes are visible in Audit Logs. Review & Exceptions records notes, correction requests and rejections. Upload corrected documents through Process Invoice for full verification.

[Independent review handover and test evidence](docs/review/handover.md)

## 1. Project Overview

PayGuard AI is an intelligent accounts payable verification system that combines generative AI, deterministic financial validation, database verification, and rule-based risk assessment.

The application processes invoice PDF documents, extracts structured financial information using Google Gemini, verifies invoice details against registered business records, identifies financial discrepancies, and generates explainable payment recommendations.

The system is designed to support financial teams while maintaining human oversight over payment decisions.

## 2. Problem Statement

Traditional accounts payable processes often involve manual invoice verification, which can lead to:

- Duplicate invoice payments
- Incorrect financial calculations
- Unauthorized bank account changes
- Overbilling
- Payments for undelivered goods
- Unverified vendors
- Missing purchase orders
- Limited audit visibility

PayGuard AI addresses these challenges through an integrated financial verification workflow.

## 3. Core Features

### AI-Powered Invoice Extraction

- Extracts structured information from invoice PDFs.
- Uses Google Gemini for intelligent document understanding.
- Extracts vendor details, invoice numbers, purchase orders, tax information, payment details, and line items.

### Financial Validation

- Validates invoice subtotal, tax, and total amounts.
- Identifies incorrect financial calculations.
- Checks mandatory invoice fields.
- Detects invalid quantities and prices.

### Three-Way Matching

Verifies consistency between:

1. Supplier Invoice
2. Purchase Order
3. Goods Receipt

The system checks vendor identity, ordered quantities, received quantities, previously billed quantities, unit prices, tax rates, and currency.

### Duplicate Invoice Detection

- SHA-256 file hash verification.
- Vendor and invoice number matching.
- Potential duplicate identification using financial and purchase order information.

### Vendor Bank Verification

- Compares invoice bank details with registered vendor records.
- Identifies unauthorized or unexplained bank account discrepancies.
- Recommends independent verification before payment.

### Financial Risk Assessment

- Deterministic rule-based risk scoring.
- Explainable risk factors.
- Risk classification from LOW to CRITICAL.
- Payment recommendations based on verification results.

### AI Exception Resolution

- Generates explanations for detected exceptions.
- Identifies possible root causes.
- Recommends corrective actions.
- Provides structured resolution steps.
- Includes a rule-based fallback when AI generation fails.

### Financial Audit Trail

- Records chronological processing events.
- Preserves verification evidence.
- Records final payment recommendations.
- Supports downloadable audit reports.

### Interactive Dashboard

- Invoice processing statistics.
- Financial risk visualization.
- Invoice processing history.
- Search and filtering.
- Detailed verification reports.
- CSV and JSON exports.


### Advanced Document Processing

- Machine-readable and image-only invoice extraction.
- Multipage invoice support.
- Gemini Vision for scanned documents.
- Text grounding for critical extracted fields.
- Financial source verification.
- Document prompt injection safeguards.

### Business Intelligence

- Ranked purchase order suggestions.
- Modified duplicate comparison.
- Visual three-way matching.
- Deduplicated financial exposure reporting.
- Verified supplier communication drafts.
- Live processing stages and execution timings.
- Interrupted-run recovery.
- Corrected submission tracking.

## 4. System Architecture

```mermaid
flowchart TD
    A[Invoice PDF Upload] --> B[PDF Text or Vision Processing]
    B --> C[Gemini AI Extraction]
    C --> D[Financial Validation]
    D --> E[Three-Way Matching]
    E --> F[Duplicate Detection]
    F --> G[Rule-Based Risk Assessment]
    G --> H[AI Exception Resolution]
    H --> I[Database Registration]
    I --> J[Final Payment Recommendation]
    J --> K[Verification Report]
    J --> L[Audit Trail]
    M[(SQLite Database)] <--> E
    M <--> F
    I --> M
    L --> M
```

## 5. Technology Stack

| Technology | Purpose |
|---|---|
| Python | Backend development |
| Streamlit | Interactive web application |
| Google Gemini | AI extraction and exception resolution |
| SQLAlchemy | Database ORM |
| SQLite | Persistent data storage |
| PyMuPDF | PDF text extraction and preview |
| Plotly | Interactive data visualization |
| Pandas | Data processing and reporting |
| ReportLab | Synthetic invoice generation |
| Pytest | Automated testing |
| SHA-256 | File fingerprinting |

## 6. Financial Risk Classification

| Risk Score | Risk Level |
|---|---|
| 0–19 | LOW |
| 20–49 | MEDIUM |
| 50–79 | HIGH |
| 80–100 | CRITICAL |

Risk scores are deterministic indicators of detected financial irregularities. They do not represent statistical fraud probabilities.

### Payment Recommendations

| Decision | Description |
|---|---|
| PAYMENT_READY | Required verification checks passed and invoice registration succeeded |
| MANUAL_REVIEW | Additional human verification is required |
| ON_HOLD | Significant financial or operational exceptions require resolution |
| BLOCKED | Critical financial risks have been detected |

Payment recommendations also depend on validation, matching, duplicate detection, and successful database registration.

## 7. Example Risk Factors

| Risk Factor | Points |
|---|---:|
| Confirmed duplicate invoice | 100 |
| Bank account mismatch | 90 |
| Incorrect purchase order ownership | 90 |
| Inactive vendor | 80 |
| Unknown vendor | 70 |
| Overbilling | 60 |
| No unbilled goods received | 60 |
| Unit price mismatch | 60 |
| Currency mismatch | 60 |
| Financial validation error | 40 |
| Potential duplicate | 40 |
| Partial delivery | 35 |
| Missing purchase order | 30 |

The combined risk score is capped at 100.

## 8. Database Design

The application uses a relational SQLite database containing the following tables:

| Table | Purpose |
|---|---|
| vendors | Registered supplier information |
| purchase_orders | Purchase order records |
| purchase_order_items | Ordered products and quantities |
| goods_receipts | Received goods information |
| invoices | Successfully registered invoices |
| invoice_items | Registered invoice line items |
| processing_runs | Invoice processing history |
| audit_logs | Chronological verification evidence |
| master_data_events | Audited vendor, PO and goods receipt changes |

Financial amounts are stored as integer paise to reduce floating-point precision issues in database records.

## 9. Project Structure

```text
PayGuard-AI/
├── app.py
├── README.md
├── requirements.txt
├── .env.example
├── .gitignore
│
├── backend/
│   ├── config.py
│   ├── database.py
│   ├── models.py
│   ├── seed_data.py
│   ├── generate_invoices.py
│   ├── extraction.py
│   ├── validation.py
│   ├── matching.py
│   ├── duplicate_detection.py
│   ├── risk_engine.py
│   ├── exception_handler.py
│   ├── pipeline.py
│   └── audit.py
│
├── database/
├── sample_invoices/
├── assets/
├── docs/
│
└── tests/
    ├── test_database.py
    ├── test_validation.py
    ├── test_matching.py
    ├── test_duplicate_detection.py
    ├── test_risk_engine.py
    ├── test_exception_handler.py
    └── test_pipeline.py
```

## 10. Installation and Setup

### Prerequisites

- Python 3.13
- macOS or Linux
- Google Gemini API access

### Local setup

    python3 -m venv .venv
    source .venv/bin/activate
    python -m pip install -r requirements.txt
    cp .env.example .env

Configure the private .env file:

    APP_ENV=development
    DEMO_MODE=true
    DEMO_RESET_ENABLED=false
    GEMINI_API_KEY=your_private_api_key
    GEMINI_MODEL=gemini-3.5-flash-lite
    ACCESS_PASSCODE=your_strong_private_passcode
    GEMINI_REQUEST_LIMIT=100
    MAX_UPLOAD_MB=5
    DEFAULT_CURRENCY=INR

Use a strong passcode of at least 16 characters.
Configure fallback models available to your API account.

Leave DATABASE_URL unset for the isolated demo database.
Synthetic master data is initialized automatically.

### Launch

    python -m streamlit run app.py

Open http://localhost:8501 and enter your passcode.

Never commit private credentials or database files.
The repository includes all 17 sample invoices.

## 11. Application Workflow

1. Open the Process Invoice page.
2. Upload an authorized invoice PDF.
3. Review the document preview.
4. Select Analyze Invoice.
5. Review extracted invoice information.
6. Examine financial validation and matching results.
7. Review detected risk factors.
8. Examine AI-generated recommendations.
9. Review the final payment recommendation.
10. Download the verification report or inspect the audit trail.

## 12. Demonstration Scenarios

| Sample | Scenario |
|---|---|
| 01 | Genuine invoice |
| 02 | Confirmed duplicate |
| 03 | Overbilling |
| 04 | Partial delivery |
| 05 | Missing purchase order |
| 06 | Changed bank details |
| 07 | Incorrect tax |
| 08 | Unknown vendor |
| 09 | Valid partial invoice |
| 10 | No goods received |
| 11 | Image-only scanned invoice |
| 12 | Alternative multipage layout |
| 13 | Bundled financial information |
| 14 | Document prompt injection |
| 15 | Modified duplicate invoice |
| 16 | Minor line rounding |
| 17 | Unauthorized unit price |

The live verification covered all 17 samples. Run 01 before 02 or 15 to establish a prior registration. [Expected and observed decisions](docs/sample-results.md)

## 13. Automated Testing

**583 passed, zero failed or skipped at release.** The full suite emitted five PyMuPDF binding deprecation warnings. [Per-test results](docs/review/test-results.xml)

Coverage includes:

- Exact financial arithmetic and tolerance boundaries
- Cumulative purchase order and receipt limits
- Concurrent duplicate registration prevention
- Corrected and repeated submissions
- Database migrations and interrupted-run recovery
- Scanned and multipage invoices
- Extraction grounding and financial provenance
- AI timeouts, retries and fallback behavior
- Modified duplicate detection
- Ranked purchase order suggestions
- Financial exposure reporting
- Supplier communication safety
- Invalid PDF and upload-size rejection
- Progressive authentication lockout
- Concurrent API request-budget enforcement

Run tests:

    python -m pip install -r requirements-dev.txt
    python -m pytest -q

External AI responses are mocked in relevant tests.
Real Gemini integration is verified separately.

## 14. Security and Responsible AI

### Application access

- Shared passcode authentication.
- Missing passcode configuration denies access.
- Authentication before dashboard initialization.
- Constant-time passcode comparison.
- Process-wide progressive lockout.
- Live countdown and progress bar.

| Round | Incorrect attempts | Lockout |
|---|---:|---:|
| First | 5 | 60 seconds |
| Second | 3 | 120 seconds |
| Third | 2 | 180 seconds |
| Fourth onwards | 2 | 300 seconds |

Successful login or 15 minutes without failed attempts
resets escalation.

### API and document protection

- Default 100 API requests per rolling 24 hours per process.
- Retries and fallbacks count towards the request budget.
- Request timeouts and bounded retries.
- Environment-based credentials.
- Default maximum PDF upload size of 5 MiB.
- Invalid and encrypted PDF rejection.
- Maximum 50 PDF pages and five vision-processing pages.
- Invoice contents treated as untrusted input.

### Financial safeguards

Monetary calculations use Decimal and integer paise.

| Arithmetic discrepancy | Classification |
|---|---|
| Up to INR 0.05 | PASS |
| Above INR 0.05 through INR 1.00 | WARNING |
| Above INR 1.00 through INR 5.00 | MANUAL_REVIEW |
| Above INR 5.00 | ON_HOLD |

Cumulative absolute line discrepancies are considered.
WARNING requires manual review.

Tolerance cannot override other financial safeguards.
Exact accounting reconciliation and transactional
revalidation are required before registration.

AI cannot override deterministic financial decisions.
Image-only invoices require independent human review.
Supplier emails are editable drafts and are never sent
automatically.

PAYMENT_READY is not an executed payment or human approval.
Document contents are transmitted to Google Gemini.
Use synthetic or explicitly authorized documents only.

## 15. Current Limitations

- Business-oriented demonstration, not a certified
  production financial system.
- AI extraction accuracy depends on document quality.
- Credit notes, discounts and zero-value invoices are
  unsupported for automatic payment registration.
- Simplified tax rules.
- Heuristic modified duplicate detection.
- Shared passcode, not individual identity management.
- Lockout and API counters reset on server restart.
- Shared lockout can affect legitimate users.
- Request budget is not a monetary spending cap.
- SQLite targets demonstration workloads.
- Cloud-local storage may be lost during restarts.
- File locking targets macOS and Linux.
- Audit logs are not independently tamper-proof.
- No actual payment execution.
- No automatic email sending.
- Production security and real-data validation are required
  before processing confidential business data.

## 16. Future Enhancements

- Individual accounts and role-based permissions.
- Individually attributable approval and segregation of duties.
- Persistent production database and encrypted backups.
- Persistent API usage tracking.
- ERP and accounting integrations.
- Independent security and accuracy testing.

## 17. Conclusion

PayGuard AI demonstrates how generative AI can be combined with deterministic financial controls to create an intelligent, explainable, and auditable accounts payable verification system.

By integrating invoice extraction, financial validation, three-way matching, duplicate detection, risk assessment, and AI-assisted exception resolution, the system supports safer and more transparent financial decision-making.

---

**PayGuard AI — Financial Intelligence. Risk Prevention.**

Version 1.0.0 | Business-Oriented Demonstration
