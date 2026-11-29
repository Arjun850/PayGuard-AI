# PayGuard AI — Business Requirements

## Business Objective

Automate invoice verification for Accounts Payable
teams while maintaining financial accuracy,
explainability and human oversight.

## Core Requirements

- Accept PDF invoices.
- Extract structured invoice information using AI.
- Validate financial calculations.
- Verify vendor and purchase order information.
- Perform three-way matching.
- Detect duplicate invoices.
- Assess financial risks.
- Produce explainable payment recommendations.
- Maintain processing history and audit trails.
- Display live processing stages and dashboard metrics.

## Decision Precedence

1. BLOCKED
2. ON_HOLD
3. MANUAL_REVIEW
4. PAYMENT_READY

The most restrictive applicable decision must prevail.

## Financial Controls

- AI extracts and explains; deterministic rules decide.
- Bank discrepancies require independent verification.
- Duplicate invoices must not create additional liabilities.
- Cumulative billing must respect eligible PO quantities.
- Financial tolerances must never override critical controls.

## Responsible AI

- Invoice content is untrusted input.
- Missing information must not be invented.
- AI must not override financial decisions.
- The application must never execute payments.

## Current Scope

PayGuard AI is a functional hiring-case prototype
using synthetic financial records.

Advanced financial controls, scanned invoice support,
live processing improvements and additional business
features are planned for version 2.

## Deployment Constraints

- API credentials must remain outside source control.
- Cloud SQLite storage may be temporary.
- Production use requires additional security,
  concurrency controls and authorized human oversight.
