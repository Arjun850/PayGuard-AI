"""Process-wide rolling API request budget."""

import threading
import time
from collections import deque


class RequestBudget:

    def __init__(self, clock=time.monotonic):

        self.clock = clock
        self._requests = deque()
        self._lock = threading.Lock()

    def reserve(self, limit):

        if not isinstance(limit, int) or not 1 <= limit <= 1000:
            return False

        with self._lock:

            now = self.clock()

            while (
                self._requests
                and self._requests[0] <= now - 86400
            ):
                self._requests.popleft()

            if len(self._requests) >= limit:
                return False

            self._requests.append(now)

            return True


API_BUDGET = RequestBudget()
