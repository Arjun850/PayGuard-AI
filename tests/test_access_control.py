from backend.access_control import (
    AccessGate,
    session_token,
    session_authorized,
)


SECRET = "synthetic-test-passcode-123"


def test_correct_passcode():

    gate = AccessGate()

    assert gate.authenticate(
        SECRET, SECRET
    ) == "AUTHORIZED"


def test_incorrect_passcode():

    gate = AccessGate()

    assert gate.authenticate(
        "incorrect", SECRET
    ) == "DENIED"


def test_missing_passcode_fails_closed():

    gate = AccessGate()

    assert gate.authenticate(
        "", ""
    ) == "UNCONFIGURED"

    assert not session_authorized(None, "")


def test_five_failed_attempts_lock_access():

    gate = AccessGate()

    for _ in range(4):

        assert gate.authenticate(
            "wrong", SECRET
        ) == "DENIED"

    assert gate.authenticate(
        "wrong", SECRET
    ) == "LOCKED"

    assert gate.authenticate(
        SECRET, SECRET
    ) == "LOCKED"


def test_lockout_expires():

    current_time = [1000.0]

    gate = AccessGate(
        clock=lambda: current_time[0]
    )

    for _ in range(5):
        gate.authenticate("wrong", SECRET)

    assert gate.remaining_lockout() == 120

    current_time[0] += 121

    assert gate.remaining_lockout() == 0

    assert gate.authenticate(
        SECRET, SECRET
    ) == "AUTHORIZED"


def test_changed_passcode_invalidates_session():

    token = session_token(SECRET)

    assert session_authorized(
        token, SECRET
    )

    assert not session_authorized(
        token, "different-test-passcode"
    )
