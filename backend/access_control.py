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

    POLICY = (
        (5, 60),
        (3, 120),
        (2, 180),
        (2, 300),
    )

    RESET_AFTER_SECONDS = 900

    def __init__(self, clock=time.monotonic):

        self.clock = clock
        self._lock = threading.Lock()

        self._failures = 0
        self._level = 0
        self._locked_until = 0
        self._active_duration = 0
        self._last_failure = None

    def _reset(self):

        self._failures = 0
        self._level = 0
        self._locked_until = 0
        self._active_duration = 0
        self._last_failure = None

    def lockout_snapshot(self):

        with self._lock:

            remaining = max(
                0,
                math.ceil(
                    self._locked_until - self.clock()
                ),
            )

            return remaining, self._active_duration

    def remaining_lockout(self):

        return self.lockout_snapshot()[0]

    def authenticate(self, supplied, secret):

        if not valid_secret(secret):
            return "UNCONFIGURED"

        with self._lock:

            now = self.clock()

            if now < self._locked_until:
                return "LOCKED"

            if (
                self._last_failure is not None
                and now - self._last_failure
                >= self.RESET_AFTER_SECONDS
            ):
                self._reset()

            correct = (
                isinstance(supplied, str)
                and len(supplied) <= 128
                and hmac.compare_digest(
                    supplied.encode("utf-8"),
                    secret.encode("utf-8"),
                )
            )

            if correct:

                self._reset()

                return "AUTHORIZED"

            self._failures += 1
            self._last_failure = now

            max_attempts, duration = self.POLICY[
                self._level
            ]

            if self._failures >= max_attempts:

                self._failures = 0
                self._active_duration = duration
                self._locked_until = now + duration

                self._level = min(
                    self._level + 1,
                    len(self.POLICY) - 1,
                )

                return "LOCKED"

            return "DENIED"


# Shared across Streamlit sessions.
ACCESS_GATE = AccessGate()
