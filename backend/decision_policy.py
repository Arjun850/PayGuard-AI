"""Deterministic payment decision precedence."""

DECISION_PRIORITY = {
    "PAYMENT_READY": 0,
    "MANUAL_REVIEW": 1,
    "ON_HOLD": 2,
    "BLOCKED": 3
}


def most_restrictive_decision(*decisions):
    """Return the safest applicable payment decision."""

    if not decisions:
        return "ON_HOLD"

    normalized = [
        decision
        if isinstance(decision, str)
        and decision in DECISION_PRIORITY
        else "ON_HOLD"
        for decision in decisions
    ]

    return max(
        normalized,
        key=DECISION_PRIORITY.__getitem__
    )


def tolerance_decision(status):
    """Translate arithmetic tolerance into a decision floor."""

    return {
        "PASS": "PAYMENT_READY",
        "WARNING": "MANUAL_REVIEW",
        "MANUAL_REVIEW": "MANUAL_REVIEW",
        "ON_HOLD": "ON_HOLD"
    }.get(status, "ON_HOLD") if isinstance(status, str) else "ON_HOLD"
