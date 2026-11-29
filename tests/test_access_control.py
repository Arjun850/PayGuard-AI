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

    assert gate.remaining_lockout() == 60

    current_time[0] += 61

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


def test_progressive_lockout_policy():

    now = [1000.0]

    gate = AccessGate(clock=lambda: now[0])

    for attempts, duration in [
        (5, 60),
        (3, 120),
        (2, 180),
        (2, 300),
        (2, 300),
    ]:

        for _ in range(attempts - 1):

            assert gate.authenticate(
                "wrong", SECRET
            ) == "DENIED"

        assert gate.authenticate(
            "wrong", SECRET
        ) == "LOCKED"

        assert gate.lockout_snapshot() == (
            duration, duration
        )

        assert gate.authenticate(
            SECRET, SECRET
        ) == "LOCKED"

        now[0] += duration

        assert gate.remaining_lockout() == 0


def test_successful_login_resets_escalation():

    now = [1000.0]

    gate = AccessGate(clock=lambda: now[0])

    for _ in range(5):
        gate.authenticate("wrong", SECRET)

    now[0] += 60

    assert gate.authenticate(
        SECRET, SECRET
    ) == "AUTHORIZED"

    for _ in range(4):

        assert gate.authenticate(
            "wrong", SECRET
        ) == "DENIED"

    assert gate.authenticate(
        "wrong", SECRET
    ) == "LOCKED"

    assert gate.remaining_lockout() == 60


def test_inactivity_resets_escalation():

    now = [1000.0]

    gate = AccessGate(clock=lambda: now[0])

    for _ in range(5):
        gate.authenticate("wrong", SECRET)

    now[0] += 900

    for _ in range(4):

        assert gate.authenticate(
            "wrong", SECRET
        ) == "DENIED"

    assert gate.authenticate(
        "wrong", SECRET
    ) == "LOCKED"

    assert gate.remaining_lockout() == 60
