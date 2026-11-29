

import pytest as _budget_pytest


@_budget_pytest.fixture(autouse=True)
def isolate_api_request_budget(monkeypatch):

    from backend import gemini_service
    from backend.api_budget import RequestBudget

    monkeypatch.setattr(
        gemini_service,
        "API_BUDGET",
        RequestBudget(),
    )
