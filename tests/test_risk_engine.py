import pytest

from backend.risk_engine import calculate_risk


@pytest.fixture
def data():
    return {
        "invoice": {
            "invoice_number": "INV-TEST-001"
        },
        "validation": {
            "is_valid": True,
            "status": "PASSED",
            "errors": [],
            "warnings": []
        },
        "matching": {
            "is_matched": True,
            "status": "MATCHED",
            "checks": []
        },
        "duplicate": {
            "is_duplicate": False,
            "status": "CLEAR",
            "matches": []
        }
    }


def run_risk(data):
    return calculate_risk(
        data["invoice"],
        data["validation"],
        data["matching"],
        data["duplicate"]
    )


def add_check(data, name, status, message):

    data["matching"]["checks"].append({
        "check": name,
        "status": status,
        "message": message
    })

    data["matching"]["is_matched"] = False

    if status == "FAILED":
        data["matching"]["status"] = "FAILED"

    elif data["matching"]["status"] != "FAILED":
        data["matching"]["status"] = "REVIEW"


def assert_risk(result, score, level, decision):

    assert result["risk_score"] == score
    assert result["risk_level"] == level
    assert result["decision"] == decision


def test_genuine_invoice(data):

    result = run_risk(data)

    assert_risk(result, 0, "LOW", "PAYMENT_READY")
    assert result["total_risk_factors"] == 0


def test_confirmed_duplicate(data):

    data["duplicate"]["is_duplicate"] = True
    data["duplicate"]["status"] = "DUPLICATE"

    assert_risk(
        run_risk(data), 100, "CRITICAL", "BLOCKED"
    )


def test_potential_duplicate(data):

    data["duplicate"]["status"] = "POTENTIAL_DUPLICATE"

    assert_risk(
        run_risk(data), 40, "MEDIUM", "MANUAL_REVIEW"
    )


def test_changed_bank_details(data):

    add_check(
        data,
        "Bank verification",
        "FAILED",
        "Bank details differ from vendor records."
    )

    assert_risk(
        run_risk(data), 90, "CRITICAL", "BLOCKED"
    )


def test_overbilling(data):

    add_check(
        data,
        "ITEM-001 ordered quantity",
        "FAILED",
        "Invoice exceeds remaining ordered quantity."
    )

    assert_risk(
        run_risk(data), 60, "HIGH", "ON_HOLD"
    )


def test_overbilling_with_shortage(data):

    add_check(
        data,
        "ITEM-001 ordered quantity",
        "FAILED",
        "Invoice exceeds remaining ordered quantity."
    )

    add_check(
        data,
        "ITEM-001 goods receipt",
        "WARNING",
        "Invoice quantity exceeds available received goods."
    )

    assert_risk(
        run_risk(data), 95, "CRITICAL", "BLOCKED"
    )


def test_partial_delivery(data):

    add_check(
        data,
        "ITEM-001 goods receipt",
        "WARNING",
        "Invoice quantity exceeds available received goods."
    )

    assert_risk(
        run_risk(data), 35, "MEDIUM", "MANUAL_REVIEW"
    )


def test_missing_purchase_order(data):

    data["validation"]["status"] = "WARNING"

    data["validation"]["warnings"] = [
        "Purchase order number is missing."
    ]

    add_check(
        data,
        "Purchase order verification",
        "WARNING",
        "Purchase order number is missing."
    )

    result = run_risk(data)

    assert_risk(result, 30, "MEDIUM", "MANUAL_REVIEW")
    assert result["total_risk_factors"] == 1


def test_incorrect_tax_amount(data):

    data["validation"]["is_valid"] = False
    data["validation"]["status"] = "FAILED"

    data["validation"]["errors"] = [
        "Incorrect tax amount."
    ]

    assert_risk(
        run_risk(data), 40, "MEDIUM", "ON_HOLD"
    )


def test_unknown_vendor(data):

    add_check(
        data,
        "Vendor verification",
        "WARNING",
        "Vendor could not be verified."
    )

    assert_risk(
        run_risk(data), 70, "HIGH", "ON_HOLD"
    )


def test_no_goods_received(data):

    add_check(
        data,
        "ITEM-001 goods receipt",
        "FAILED",
        "No unbilled received goods are available."
    )

    assert_risk(
        run_risk(data), 60, "HIGH", "ON_HOLD"
    )


def test_inactive_vendor(data):

    add_check(
        data,
        "Vendor status",
        "FAILED",
        "Vendor is not active."
    )

    assert_risk(
        run_risk(data), 80, "CRITICAL", "BLOCKED"
    )


def test_wrong_vendor_purchase_order(data):

    add_check(
        data,
        "PO ownership",
        "FAILED",
        "Purchase order belongs to a different vendor."
    )

    assert_risk(
        run_risk(data), 90, "CRITICAL", "BLOCKED"
    )


def test_price_mismatch(data):

    add_check(
        data,
        "Item 1 price",
        "FAILED",
        "Invoice unit price differs from PO price."
    )

    assert_risk(
        run_risk(data), 60, "HIGH", "ON_HOLD"
    )


def test_currency_mismatch(data):

    add_check(
        data,
        "Currency verification",
        "FAILED",
        "Invoice and purchase order currencies differ."
    )

    assert_risk(
        run_risk(data), 60, "HIGH", "ON_HOLD"
    )


def test_maximum_risk_score(data):

    data["duplicate"]["is_duplicate"] = True
    data["duplicate"]["status"] = "DUPLICATE"

    add_check(
        data,
        "Bank verification",
        "FAILED",
        "Bank details mismatch."
    )

    result = run_risk(data)

    assert_risk(result, 100, "CRITICAL", "BLOCKED")
    assert result["total_risk_factors"] == 2


def test_repeated_validation_errors(data):

    data["validation"]["is_valid"] = False
    data["validation"]["status"] = "FAILED"

    data["validation"]["errors"] = [
        "Incorrect subtotal.",
        "Incorrect tax amount.",
        "Incorrect total amount."
    ]

    result = run_risk(data)

    assert_risk(result, 40, "MEDIUM", "ON_HOLD")
    assert result["total_risk_factors"] == 1


def test_incomplete_verification_safety(data):

    data["matching"]["is_matched"] = False
    data["matching"]["status"] = "REVIEW"

    result = run_risk(data)

    assert_risk(result, 0, "LOW", "MANUAL_REVIEW")

def set_tolerance(data, status):
    data["validation"]["financial_evidence"] = {
        "tolerance": {
            "status": status
        }
    }


def test_tolerance_cannot_override_duplicate(data):
    set_tolerance(data, "PASS")

    data["duplicate"]["is_duplicate"] = True
    data["duplicate"]["status"] = "DUPLICATE"

    assert run_risk(data)["decision"] == "BLOCKED"


def test_tolerance_cannot_override_bank_mismatch(data):
    set_tolerance(data, "PASS")

    add_check(
        data,
        "Bank verification",
        "FAILED",
        "Bank details mismatch."
    )

    assert run_risk(data)["decision"] == "BLOCKED"


def test_tolerance_cannot_override_price_mismatch(data):
    set_tolerance(data, "PASS")

    add_check(
        data,
        "Item 1 price",
        "FAILED",
        "Unauthorized unit price."
    )

    assert run_risk(data)["decision"] == "ON_HOLD"


def test_tolerance_requires_manual_review(data):
    set_tolerance(data, "MANUAL_REVIEW")

    assert run_risk(data)["decision"] == "MANUAL_REVIEW"


def test_tolerance_requires_hold(data):
    set_tolerance(data, "ON_HOLD")

    assert run_risk(data)["decision"] == "ON_HOLD"


def test_blocked_overrides_tolerance_review(data):
    set_tolerance(data, "MANUAL_REVIEW")

    data["duplicate"]["is_duplicate"] = True
    data["duplicate"]["status"] = "DUPLICATE"

    assert run_risk(data)["decision"] == "BLOCKED"


def test_invalid_tolerance_fails_safely(data):
    set_tolerance(data, "INVALID")

    assert run_risk(data)["decision"] == "ON_HOLD"


def test_decision_constraints_evidence(data):
    set_tolerance(data, "MANUAL_REVIEW")

    result = run_risk(data)

    assert {
        "source": "ARITHMETIC_TOLERANCE",
        "decision": "MANUAL_REVIEW"
    } in result["decision_constraints"]


@pytest.mark.parametrize(
    "code,status,score,level,decision",
    [
        ("BANK_MISMATCH", "FAILED", 90, "CRITICAL", "BLOCKED"),
        ("PARTIAL_DELIVERY", "WARNING", 35, "MEDIUM", "MANUAL_REVIEW"),
        ("NO_GOODS_RECEIVED", "FAILED", 60, "HIGH", "ON_HOLD"),
        ("PO_MONETARY_LIMIT_EXCEEDED", "FAILED", 60, "HIGH", "ON_HOLD"),
        ("ORDER_QUANTITY_EXCEEDED", "FAILED", 60, "HIGH", "ON_HOLD"),
        ("UNIT_PRICE_MISMATCH", "FAILED", 60, "HIGH", "ON_HOLD"),
        ("UNKNOWN_VENDOR", "WARNING", 70, "HIGH", "ON_HOLD"),
        ("TAX_RATE_MISMATCH", "FAILED", 40, "MEDIUM", "ON_HOLD")
    ]
)
def test_machine_readable_risk_codes(
    data, code, status, score, level, decision
):
    add_check(
        data,
        "Completely renamed check",
        status,
        "Human-readable message has changed."
    )

    data["matching"]["checks"][-1]["code"] = code

    assert_risk(
        run_risk(data),
        score,
        level,
        decision
    )


def test_overbilling_not_double_counted(data):

    for code in [
        "ORDER_QUANTITY_EXCEEDED",
        "PO_MONETARY_LIMIT_EXCEEDED"
    ]:

        add_check(
            data,
            "Financial limit check",
            "FAILED",
            "Financial limit exceeded."
        )

        data["matching"]["checks"][-1]["code"] = code

    result = run_risk(data)

    assert_risk(result, 60, "HIGH", "ON_HOLD")
    assert result["total_risk_factors"] == 1


def test_unknown_machine_code_fails_safely(data):

    add_check(
        data,
        "New check",
        "WARNING",
        "Unknown risk condition."
    )

    data["matching"]["checks"][-1]["code"] = "UNKNOWN_CODE"

    result = run_risk(data)

    assert result["decision"] == "ON_HOLD"


def test_duplicate_status_alone_is_critical(data):

    data["duplicate"]["is_duplicate"] = False
    data["duplicate"]["status"] = "DUPLICATE"

    assert_risk(
        run_risk(data), 100, "CRITICAL", "BLOCKED"
    )


@pytest.mark.parametrize(
    "code,score",
    [
        ("MISSING_PO", 30),
        ("MISSING_BANK", 30),
        ("MISSING_GSTIN", 30),
        ("HEADER_IMBALANCE", 20),
        ("EXCESS_PRECISION", 20)
    ]
)
def test_structured_validation_warning(data, code, score):

    data["validation"]["status"] = "WARNING"

    data["validation"]["issues"] = [{
        "code": code,
        "severity": "WARNING",
        "message": "Completely changed message."
    }]

    assert_risk(
        run_risk(data),
        score,
        "MEDIUM",
        "MANUAL_REVIEW"
    )


def test_structured_validation_error(data):

    data["validation"]["is_valid"] = False
    data["validation"]["status"] = "FAILED"

    data["validation"]["issues"] = [{
        "code": "INVALID_NUMERIC_DATA",
        "severity": "ERROR",
        "message": "Changed validation message."
    }]

    assert_risk(
        run_risk(data),
        40,
        "MEDIUM",
        "ON_HOLD"
    )


def test_unknown_validation_warning_code(data):

    data["validation"]["status"] = "WARNING"

    data["validation"]["issues"] = [{
        "code": "UNKNOWN_NEW_CODE",
        "severity": "WARNING",
        "message": "Unrecognized validation condition."
    }]

    assert_risk(
        run_risk(data),
        50,
        "HIGH",
        "ON_HOLD"
    )
