from backend.exposure import calculate_exposure


def make_record(
    number="INV-001",
    amount="11800.00",
    currency="INR",
    decision="MANUAL_REVIEW",
    invoice_id=None,
    status="COMPLETED",
    superseded=False,
    duplicate=None,
    shortage=0,
):

    return {
        "invoice_id": invoice_id,
        "status": status,
        "superseded": superseded,
        "result": {
            "decision": decision,
            "invoice": {
                "invoice_number": number,
                "total_amount": amount,
                "currency": currency,
            },
            "matching": {
                "vendor_id": 1,
                "three_way_lines": [{
                    "currency": currency,
                    "shortage_value_paise": shortage,
                }],
            },
            "duplicate": duplicate or {
                "status": "CLEAR",
            },
        },
    }


def test_exposure_amounts_use_exact_paise():

    result = calculate_exposure([
        make_record(amount="11800.01"),
    ])

    summary = result["currencies"]["INR"]

    assert summary["decision_amounts_paise"][
        "MANUAL_REVIEW"
    ] == 1180001


def test_repeated_submission_not_double_counted():

    result = calculate_exposure([
        make_record(),
        make_record(),
        make_record(),
    ])

    assert result["currencies"]["INR"][
        "decision_amounts_paise"
    ]["MANUAL_REVIEW"] == 1180000

    assert result["excluded"]["repeated_identity"] == 2


def test_registered_invoice_takes_priority():

    result = calculate_exposure([
        make_record(decision="BLOCKED"),
        make_record(
            decision="PAYMENT_READY",
            invoice_id=1,
        ),
    ])

    amounts = result["currencies"]["INR"][
        "decision_amounts_paise"
    ]

    assert amounts["PAYMENT_READY"] == 1180000
    assert amounts["BLOCKED"] == 0


def test_confirmed_duplicates_separately_counted():

    duplicate = make_record(
        decision="BLOCKED",
        duplicate={
            "status": "DUPLICATE",
            "is_duplicate": True,
            "matches": [{
                "severity": "HIGH",
                "existing_invoice_id": 1,
            }],
        },
    )

    original = make_record(
        decision="PAYMENT_READY",
        invoice_id=1,
    )

    result = calculate_exposure([
        duplicate, duplicate, original,
    ])

    summary = result["currencies"]["INR"]

    assert summary["decision_amounts_paise"][
        "PAYMENT_READY"
    ] == 1180000

    assert summary["decision_amounts_paise"][
        "BLOCKED"
    ] == 0

    assert summary[
        "confirmed_duplicate_exposure_paise"
    ] == 1180000


def test_superseded_records_excluded():

    result = calculate_exposure([
        make_record(amount="10000"),
        make_record(
            amount="20000",
            superseded=True,
        ),
    ])

    assert result["currencies"]["INR"][
        "decision_amounts_paise"
    ]["MANUAL_REVIEW"] == 1000000

    assert result["excluded"]["superseded"] == 1


def test_currencies_not_combined():

    result = calculate_exposure([
        make_record(number="INV-001", currency="INR"),
        make_record(number="INV-002", currency="USD"),
    ])

    assert set(result["currencies"]) == {"INR", "USD"}

    for currency in ("INR", "USD"):

        assert result["currencies"][currency][
            "decision_amounts_paise"
        ]["MANUAL_REVIEW"] == 1180000


def test_invalid_amount_not_counted_as_zero():

    result = calculate_exposure([
        make_record(amount=None),
    ])

    assert result["currencies"] == {}

    assert result["excluded"][
        "invalid_amount_or_currency"
    ] == 1


def test_potential_duplicate_and_shortage_indicators():

    result = calculate_exposure([
        make_record(
            shortage=500000,
            duplicate={
                "status": "POTENTIAL_DUPLICATE",
            },
        ),
    ])

    summary = result["currencies"]["INR"]

    assert summary["decision_amounts_paise"][
        "MANUAL_REVIEW"
    ] == 1180000

    assert summary[
        "potential_duplicate_exposure_paise"
    ] == 1180000

    assert summary[
        "unreceived_goods_value_paise"
    ] == 500000


def test_registered_recovery_hold():

    result = calculate_exposure([
        make_record(
            status="FAILED",
            invoice_id=1,
            decision="ON_HOLD",
        ),
    ])

    assert result["currencies"]["INR"][
        "decision_amounts_paise"
    ]["ON_HOLD"] == 1180000


def test_transient_failures_excluded():

    result = calculate_exposure([
        make_record(status="FAILED"),
        make_record(status="PROCESSING"),
    ])

    assert result["currencies"] == {}

    assert result["excluded"]["incomplete_runs"] == 2
