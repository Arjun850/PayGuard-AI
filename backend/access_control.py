"""Shared access protection for the limited-access demo."""

import hashlib
import hmac
import math
import threading
import time


def valid_secret(secret):
    return (
        isinstance(secret, str)
        and 16 <= len(secret) <= 128
        and secret == secret.strip()
    )


def session_token(secret):

    if not valid_secret(secret):
        return None

    return hashlib.sha256(
        secret.encode("utf-8")
    ).hexdigest()


def session_authorized(token, secret):

    expected = session_token(secret)

    return (
        expected is not None
        and isinstance(token, str)
        and hmac.compare_digest(
            token.encode("utf-8"),
            expected.encode("utf-8"),
        )
    )


class AccessGate:

    def __init__(
        self,
        max_attempts=5,
        lockout_seconds=120,
        clock=time.monotonic,
    ):
        self.max_attempts = max_attempts
        self.lockout_seconds = lockout_seconds
        self.clock = clock

        self._lock = threading.Lock()
        self._failures = 0
        self._locked_until = 0

    def remaining_lockout(self):

        with self._lock:

            return max(
                0,
                math.ceil(
                    self._locked_until - self.clock()
                ),
            )

    def authenticate(self, supplied, secret):

        if not valid_secret(secret):
            return "UNCONFIGURED"

        with self._lock:

            now = self.clock()

            if now < self._locked_until:
                return "LOCKED"

            correct = (
                isinstance(supplied, str)
                and len(supplied) <= 128
                and hmac.compare_digest(
                    supplied.encode("utf-8"),
                    secret.encode("utf-8"),
                )
            )

            if correct:

                self._failures = 0
                self._locked_until = 0

                return "AUTHORIZED"

            self._failures += 1

            if self._failures >= self.max_attempts:

                self._failures = 0

                self._locked_until = (
                    now + self.lockout_seconds
                )

                return "LOCKED"

            return "DENIED"


# Shared across Streamlit sessions within one server process.
ACCESS_GATE = AccessGate()
