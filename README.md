
# 🛡️ PayGuard AI

### Intelligent Accounts Payable Protection

An AI-assisted financial verification and invoice risk assessment system designed to identify invoice irregularities, prevent duplicate payment recommendations, and support safer accounts payable decisions.

![Python](https://img.shields.io/badge/Python-3.13-blue)
![Streamlit](https://img.shields.io/badge/Streamlit-Frontend-red)
![Gemini](https://img.shields.io/badge/Google-Gemini_AI-blue)
![Database](https://img.shields.io/badge/Database-SQLite-green)
![Tests](https://img.shields.io/badge/Tests-78_Passed-brightgreen)
![Version](https://img.shields.io/badge/Version-1.0.0-orange)

---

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

## 4. System Architecture

```mermaid
flowchart TD
    A[Invoice PDF Upload] --> B[PDF Text Extraction]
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

- Python 3.13 recommended
- pip
- Google Gemini API key
- Internet connection for AI-powered processing

### Step 1: Open the Project

```bash
cd PayGuard-AI
```

### Step 2: Create a Virtual Environment

```bash
python3 -m venv .venv
```

Activate on macOS or Linux:

```bash
source .venv/bin/activate
```

Activate on Windows:

```bash
.venv\Scripts\activate
```

### Step 3: Install Dependencies

```bash
pip install -r requirements.txt
```

### Step 4: Configure Environment Variables

Create a local environment configuration file:

```bash
cp .env.example .env
```

Configure the following variables:

```env
APP_NAME="PayGuard AI"
APP_ENV=development
DATABASE_URL=sqlite:///database/payguard.db
GEMINI_API_KEY=your_api_key_here
GEMINI_MODEL=gemini-3.5-flash-lite
DEFAULT_CURRENCY=INR
MAX_UPLOAD_MB=20
```

Use a Gemini model available to your API account.

Never commit the `.env` file or expose API credentials publicly.

### Step 5: Initialize the Database

```bash
python -c "from backend.database import init_db; init_db()"
```

### Step 6: Populate Demonstration Data

```bash
python -m backend.seed_data
```

### Step 7: Generate Sample Invoices

```bash
python -m backend.generate_invoices
```

### Step 8: Launch the Application

```bash
streamlit run app.py
```

Open the application at:

http://localhost:8501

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

The project includes ten synthetic invoice documents.

| Sample Invoice | Demonstration Scenario |
|---|---|
| 01_genuine_invoice.pdf | Genuine invoice |
| 02_duplicate_invoice.pdf | Duplicate invoice |
| 03_overbilling.pdf | Excessive billed quantity |
| 04_partial_delivery.pdf | Insufficient received quantity |
| 05_missing_po.pdf | Missing purchase order |
| 06_changed_bank.pdf | Bank account discrepancy |
| 07_incorrect_tax.pdf | Incorrect tax calculation |
| 08_unknown_vendor.pdf | Unregistered vendor |
| 09_valid_partial_invoice.pdf | Valid partial billing |
| 10_no_goods_received.pdf | No available received goods |

For duplicate detection, process the genuine invoice before its duplicate.

Demonstration outcomes depend on the current database state. Previously registered invoices affect duplicate detection and remaining billable quantities.

All sample invoices contain synthetic demonstration data.

## 13. Automated Testing

The project includes automated unit and integration tests.

| Test Module | Tests Passed |
|---|---:|
| Database | 6 |
| Financial Validation | 8 |
| Three-Way Matching | 12 |
| Duplicate Detection | 9 |
| Risk Engine | 18 |
| Exception Handler | 12 |
| Processing Pipeline | 13 |
| **Total** | **78** |

Install development dependencies and run the complete test suite:

```bash
pip install -r requirements-dev.txt
```

```bash
python -m pytest tests/ -v
```

The recorded development test run completed with 78 passing tests and no test failures.

External AI responses are mocked in relevant automated tests. Live AI behavior is evaluated separately through manual demonstration scenarios.

## 14. Security and Responsible AI

PayGuard AI follows a human-in-the-loop decision-support approach.

- AI-generated recommendations cannot override deterministic payment decisions.
- Critical financial exceptions prevent payment-ready recommendations.
- Invoice registration failures prevent payment-ready outcomes.
- API credentials are managed through environment variables.
- Invoice text is treated as untrusted input.
- Financial verification evidence is recorded in audit logs.
- Human approval is required before actual payments.
- Only authorized documents should be uploaded.
- Invoice text is transmitted to Google Gemini for AI processing.

## 15. Current Limitations

- The application is an educational prototype.
- Scanned image-only invoices may require OCR, which is not currently implemented.
- AI extraction accuracy depends on document quality and model behavior.
- Gemini API availability and usage limits may affect processing.
- Financial validation uses simplified demonstration tax rules.
- SQLite is used for local demonstration rather than enterprise-scale deployment.
- Risk scores are rule-based and are not fraud probabilities.
- The application does not execute actual financial transactions.
- Production deployment would require additional authentication, authorization, security, privacy, and concurrency controls.

## 16. Future Enhancements

- OCR support for scanned invoices.
- Role-based authentication.
- Enterprise ERP integration.
- Multi-user approval workflows.
- Advanced anomaly detection.
- Machine learning-based risk assessment.
- Multi-currency support.
- Enhanced reporting and analytics.
- PostgreSQL database migration.
- Email and notification integration.

## 17. Conclusion

PayGuard AI demonstrates how generative AI can be combined with deterministic financial controls to create an intelligent, explainable, and auditable accounts payable verification system.

By integrating invoice extraction, financial validation, three-way matching, duplicate detection, risk assessment, and AI-assisted exception resolution, the system supports safer and more transparent financial decision-making.

---

**PayGuard AI — Financial Intelligence. Risk Prevention.**

Version 1.0.0 | Educational Prototype
