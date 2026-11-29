import pytest

from backend.decision_policy import (
    most_restrictive_decision,
    tolerance_decision
)


@pytest.mark.parametrize(
    "decisions, expected",
    [
        (["PAYMENT_READY"], "PAYMENT_READY"),
        (["PAYMENT_READY", "MANUAL_REVIEW"], "MANUAL_REVIEW"),
        (["MANUAL_REVIEW", "ON_HOLD"], "ON_HOLD"),
        (["ON_HOLD", "BLOCKED"], "BLOCKED"),
        (["BLOCKED", "PAYMENT_READY"], "BLOCKED"),
        (["BLOCKED", "MANUAL_REVIEW"], "BLOCKED"),
        (["ON_HOLD", "PAYMENT_READY"], "ON_HOLD"),
        (["PAYMENT_READY", "UNKNOWN"], "ON_HOLD"),
        (["BLOCKED", None], "BLOCKED"),
        ([], "ON_HOLD")
    ]
)
def test_decision_precedence(decisions, expected):
    assert most_restrictive_decision(*decisions) == expected


@pytest.mark.parametrize(
    "status, expected",
    [
        ("PASS", "PAYMENT_READY"),
        ("WARNING", "MANUAL_REVIEW"),
        ("MANUAL_REVIEW", "MANUAL_REVIEW"),
        ("ON_HOLD", "ON_HOLD"),
        ("UNKNOWN", "ON_HOLD"),
        (None, "ON_HOLD")
    ]
)
def test_tolerance_decision(status, expected):
    assert tolerance_decision(status) == expected
