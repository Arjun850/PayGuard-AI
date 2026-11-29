
import json

from backend.risk_rules import MATCHING_RISK_RULES

from backend.decision_policy import (
    most_restrictive_decision,
    tolerance_decision
)


def calculate_risk(invoice, validation, matching, duplicate):

    factors = {}

    def add_factor(code, points, reason):
        if code not in factors:
            factors[code] = {
                "code": code,
                "points": points,
                "reason": reason
            }

    # 1. Duplicate detection

    if (
        duplicate.get("is_duplicate")
        or duplicate.get("status") == "DUPLICATE"
    ):
        add_factor(
            "DUPLICATE_INVOICE",
            100,
            "Confirmed duplicate invoice detected."
        )

    elif duplicate.get("status") == "POTENTIAL_DUPLICATE":
        add_factor(
            "POTENTIAL_DUPLICATE",
            40,
            "Potential duplicate invoice detected."
        )

    # 2. Invoice validation

    if "issues" in validation:

        warning_rules = {
            "MISSING_PO": ("MISSING_PO", 30),
            "MISSING_BANK": ("MISSING_BANK", 30),
            "MISSING_GSTIN": ("MISSING_GSTIN", 30),
            "HEADER_IMBALANCE": ("VALIDATION_WARNING", 20),
            "CUMULATIVE_DISCREPANCY": ("VALIDATION_WARNING", 20),
            "ROUNDING_DISCREPANCY": ("VALIDATION_WARNING", 20),
            "EXCESS_PRECISION": ("VALIDATION_WARNING", 20)
        }

        for issue in validation["issues"]:

            code = issue["code"]
            severity = issue["severity"]
            message = issue["message"]

            if severity == "ERROR":
                add_factor(
                    "VALIDATION_ERROR",
                    40,
                    message
                )

            elif severity == "WARNING" and code in warning_rules:
                factor_code, points = warning_rules[code]
                add_factor(factor_code, points, message)

            else:
                add_factor(
                    "UNKNOWN_VALIDATION_CODE",
                    50,
                    message
                )

    else:
        # Legacy validation compatibility.

        for error in validation.get("errors", []):

            add_factor(
                "VALIDATION_ERROR",
                40,
                "Invoice contains financial or data validation errors."
            )

        for warning in validation.get("warnings", []):

            message = warning.lower()

            if "purchase order" in message:
                add_factor(
                    "MISSING_PO", 30, warning
                )

            elif "bank" in message:
                add_factor(
                    "MISSING_BANK", 30, warning
                )

            elif "gstin" in message:
                add_factor(
                    "MISSING_GSTIN", 30, warning
                )

            else:
                add_factor(
                    "VALIDATION_WARNING", 20, warning
                )


    # 3. Three-way matching

    for check in matching.get("checks", []):

        if check["status"] == "PASSED":
            continue

        message = check["message"]
        code = check.get("code")

        if code is not None:

            rule = MATCHING_RISK_RULES.get(code)

            if rule is not None:
                factor_code, points = rule
                add_factor(factor_code, points, message)

            else:
                add_factor(
                    "UNKNOWN_MATCHING_CODE",
                    50,
                    "Unrecognized matching risk code: " + str(code)
                )

            continue

        # Compatibility for legacy matching results.
        name = check["check"].lower()
        lower_message = message.lower()

        if "bank verification" in name:

            if check["status"] == "FAILED":
                add_factor(
                    "BANK_MISMATCH", 90, message
                )
            else:
                add_factor(
                    "MISSING_BANK", 30, message
                )

        elif "vendor verification" in name:
            add_factor(
                "UNKNOWN_VENDOR", 70, message
            )

        elif "vendor status" in name:
            add_factor(
                "INACTIVE_VENDOR", 80, message
            )

        elif "po ownership" in name:
            add_factor(
                "WRONG_VENDOR_PO", 90, message
            )

        elif "purchase order verification" in name:
            add_factor(
                "MISSING_PO", 30, message
            )

        elif "ordered quantity" in name:
            add_factor(
                "OVERBILLING", 60, message
            )

        elif "goods receipt" in name:

            if "no unbilled" in lower_message:
                add_factor(
                    "NO_GOODS_RECEIVED", 60, message
                )
            else:
                add_factor(
                    "PARTIAL_DELIVERY", 35, message
                )

        elif "price" in name:
            add_factor(
                "PRICE_MISMATCH", 60, message
            )

        elif "tax rate" in name:
            add_factor(
                "TAX_MISMATCH", 40, message
            )

        elif "currency" in name:
            add_factor(
                "CURRENCY_MISMATCH", 60, message
            )

        elif "identification" in name:
            add_factor(
                "UNKNOWN_ITEM", 40, message
            )

        else:
            add_factor(
                "OTHER_" + name.upper().replace(" ", "_"),
                40 if check["status"] == "FAILED" else 20,
                message
            )

    # Independent extraction verification.

    grounding_required = (
        "grounding" in invoice
        or "ai_metadata" in invoice
        or "extraction_method" in invoice
    )

    grounding = invoice.get("grounding")

    grounding_verified = (
        invoice.get("extraction_method", "PDF_TEXT") == "PDF_TEXT"
        and isinstance(grounding, dict)
        and grounding.get("status") == "TEXT_MATCH"
        and grounding.get("checks") == {
            "invoice_number": "FOUND",
            "total_amount": "FOUND",
            "bank_account": "FOUND",
        }
    )

    if grounding_required and not grounding_verified:

        add_factor(
            "EXTRACTION_UNVERIFIED",
            0,
            "Invoice number, total or bank account could not be independently "
            "verified against labeled document content. "
            "Human review is required."
        )

    # 4. Calculate final risk score

    risk_score = min(
        100,
        sum(f["points"] for f in factors.values())
    )

    if risk_score >= 80:
        risk_level = "CRITICAL"

    elif risk_score >= 50:
        risk_level = "HIGH"

    elif risk_score >= 20:
        risk_level = "MEDIUM"

    else:
        risk_level = "LOW"

    # 5. Final payment recommendation

    all_checks_passed = (
        validation.get("is_valid") is True
        and validation.get("status") == "PASSED"
        and matching.get("is_matched") is True
        and matching.get("status") == "MATCHED"
        and duplicate.get("status") == "CLEAR"
    )

    if risk_level == "CRITICAL":
        decision = "BLOCKED"

    elif (
        risk_level == "HIGH"
        or validation.get("is_valid") is not True
        or matching.get("status") == "FAILED"
    ):
        decision = "ON_HOLD"

    elif not all_checks_passed or risk_score >= 20:
        decision = "MANUAL_REVIEW"

    else:
        decision = "PAYMENT_READY"

    # 6. Enforce strict decision precedence

    decision_constraints = [
        {
            "source": "RISK_ENGINE",
            "decision": decision
        }
    ]

    if (
        duplicate.get("is_duplicate") is True
        or duplicate.get("status") == "DUPLICATE"
    ):
        decision_constraints.append({
            "source": "CONFIRMED_DUPLICATE",
            "decision": "BLOCKED"
        })

    if (
        validation.get("is_valid") is not True
        or validation.get("status") == "FAILED"
    ):
        decision_constraints.append({
            "source": "FINANCIAL_VALIDATION",
            "decision": "ON_HOLD"
        })

    if matching.get("status") == "FAILED":
        decision_constraints.append({
            "source": "THREE_WAY_MATCHING",
            "decision": "ON_HOLD"
        })

    financial_evidence = validation.get(
        "financial_evidence"
    )

    if financial_evidence is not None:

        tolerance = (
            financial_evidence.get("tolerance", {})
            if isinstance(financial_evidence, dict)
            else {}
        )

        status = (
            tolerance.get("status")
            if isinstance(tolerance, dict)
            else None
        )

        decision_constraints.append({
            "source": "ARITHMETIC_TOLERANCE",
            "decision": tolerance_decision(status)
        })

    if grounding_required:

        decision_constraints.append({
            "source": "EXTRACTION_GROUNDING",
            "decision": (
                "PAYMENT_READY"
                if grounding_verified
                else "MANUAL_REVIEW"
            )
        })

    decision = most_restrictive_decision(
        *[
            constraint["decision"]
            for constraint in decision_constraints
        ]
    )

    return {
        "decision_constraints": decision_constraints,
        "invoice_number": invoice.get("invoice_number"),
        "risk_score": risk_score,
        "risk_level": risk_level,
        "decision": decision,
        "risk_factors": list(factors.values()),
        "total_risk_factors": len(factors)
    }


if __name__ == "__main__":

    from backend.extraction import extract_invoice
    from backend.validation import validate_invoice
    from backend.matching import match_invoice
    from backend.duplicate_detection import detect_duplicate

    invoice = extract_invoice(
        "sample_invoices/01_genuine_invoice.pdf"
    )

    validation = validate_invoice(invoice)
    matching = match_invoice(invoice)

    duplicate = detect_duplicate(
        invoice,
        vendor_id=matching["vendor_id"],
        po_id=matching["po_id"]
    )

    result = calculate_risk(
        invoice,
        validation,
        matching,
        duplicate
    )

    print("PayGuard AI - Financial Risk Engine")
    print("=" * 50)
    print(json.dumps(result, indent=4))
    print("=" * 50)
