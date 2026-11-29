from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock

import pytest

from backend.api_budget import RequestBudget
from backend import gemini_service


def test_budget_limit():

    budget = RequestBudget()

    assert budget.reserve(2)
    assert budget.reserve(2)
    assert not budget.reserve(2)


def test_budget_expires_after_24_hours():

    now = [1000.0]

    budget = RequestBudget(
        clock=lambda: now[0]
    )

    assert budget.reserve(1)

    now[0] += 86399

    assert not budget.reserve(1)

    now[0] += 1

    assert budget.reserve(1)


def test_concurrent_requests_respect_budget():

    budget = RequestBudget()

    with ThreadPoolExecutor(max_workers=20) as pool:

        results = list(
            pool.map(
                lambda _: budget.reserve(10),
                range(50),
            )
        )

    assert sum(results) == 10


@pytest.mark.parametrize("limit", [0, -1, 1001])
def test_invalid_budget_rejected(limit):

    assert not RequestBudget().reserve(limit)


def test_fallback_cannot_bypass_budget(monkeypatch):

    monkeypatch.setenv("GEMINI_API_KEY", "fake-test-key")
    monkeypatch.setenv("GEMINI_MODEL", "test-primary")
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", "test-fallback")
    monkeypatch.setenv("GEMINI_REQUEST_LIMIT", "1")

    monkeypatch.setattr(
        gemini_service,
        "API_BUDGET",
        RequestBudget(),
    )

    client = MagicMock()

    client.models.generate_content.return_value.text = (
        "Invalid JSON"
    )

    monkeypatch.setattr(
        gemini_service.genai,
        "Client",
        lambda **kwargs: client,
    )

    with pytest.raises(
        gemini_service.GeminiServiceError,
        match="API request limit reached",
    ) as exc:

        gemini_service.generate_json("Synthetic test")

    assert client.models.generate_content.call_count == 1

    assert exc.value.attempts[-1]["reason"] == (
        "API_BUDGET_EXHAUSTED"
    )

    client.close.assert_called_once()
