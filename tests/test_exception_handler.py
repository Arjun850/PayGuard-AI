import json
from unittest.mock import MagicMock

import pytest

import backend.exception_handler as handler


@pytest.fixture
def data():
    return {
        "invoice": {
            "invoice_number": "INV-TEST-001",
            "total_amount": 11800,
            "currency": "INR"
        },
        "validation": {
            "errors": [],
            "warnings": []
        },
        "matching": {
            "checks": [
                {
                    "check": "Bank verification",
                    "status": "FAILED",
                    "message": "Bank details mismatch."
                }
            ]
        },
        "duplicate": {
            "status": "CLEAR"
        },
        "risk": {
            "decision": "BLOCKED",
            "risk_score": 90,
            "risk_level": "CRITICAL",
            "risk_factors": [
                {
                    "code": "BANK_MISMATCH",
                    "points": 90,
                    "reason": "Bank details mismatch."
                }
            ]
        }
    }


@pytest.fixture
def ai_response():
    return {
        "summary": "Bank details mismatch detected.",
        "root_cause": "Bank details differ from vendor master.",
        "recommended_action": "Verify bank details independently.",
        "resolution_steps": [
            "Verify invoice against original records.",
            "Review all detected risk factors.",
            "Obtain authorized human approval."
        ],
        "responsible_team": "Accounts Payable"
    }


@pytest.fixture
def mock_client(monkeypatch):

    monkeypatch.setenv(
        "GEMINI_API_KEY", "synthetic-test-key"
    )
    monkeypatch.setenv(
        "GEMINI_MODEL", "test-primary-model"
    )
    monkeypatch.setenv(
        "GEMINI_FALLBACK_MODEL", ""
    )
    monkeypatch.setenv(
        "GEMINI_SECONDARY_FALLBACK_MODEL", ""
    )


    client = MagicMock()
    constructor = MagicMock(return_value=client)

    monkeypatch.setattr(
        handler.gemini_service.genai,
        "Client",
        constructor
    )

    return constructor, client


def run_handler(data):

    return handler.resolve_exception(
        data["invoice"],
        data["validation"],
        data["matching"],
        data["duplicate"],
        data["risk"]
    )


def set_response(mock_client, response):

    _, client = mock_client

    client.models.generate_content.return_value.text = (
        json.dumps(response)
    )


def assert_fallback(result):

    assert result["generated_by"] == "RULE_BASED_FALLBACK"
    assert result["requires_review"] is True
    assert result["payment_decision"] == "BLOCKED"
    assert len(result["resolution_steps"]) > 0


def test_payment_ready_without_api(data, mock_client):

    data["risk"]["decision"] = "PAYMENT_READY"
    data["risk"]["risk_score"] = 0
    data["risk"]["risk_level"] = "LOW"
    data["risk"]["risk_factors"] = []
    data["matching"]["checks"] = []

    result = run_handler(data)

    assert result["requires_review"] is False
    assert result["generated_by"] == "RULE_ENGINE"
    assert result["payment_decision"] == "PAYMENT_READY"

    constructor, _ = mock_client
    constructor.assert_not_called()


def test_valid_ai_response(data, ai_response, mock_client):

    set_response(mock_client, ai_response)

    result = run_handler(data)

    assert result["generated_by"] == "GEMINI_AI"
    assert result["requires_review"] is True
    assert result["summary"] != ai_response["summary"]
    assert result["root_cause"] == "Bank details mismatch."


def test_resolution_steps(data, ai_response, mock_client):

    set_response(mock_client, ai_response)

    result = run_handler(data)

    assert isinstance(result["resolution_steps"], list)
    assert result["resolution_steps"][:3] == ai_response["resolution_steps"]


def test_payment_decision_cannot_be_overridden(
    data, ai_response, mock_client
):

    ai_response["payment_decision"] = "PAYMENT_READY"
    ai_response["requires_review"] = False
    ai_response["priority"] = "LOW"

    set_response(mock_client, ai_response)

    result = run_handler(data)

    assert result["payment_decision"] == "BLOCKED"
    assert result["requires_review"] is True
    assert result["priority"] == "CRITICAL"


def test_api_failure(data, mock_client):

    _, client = mock_client

    client.models.generate_content.side_effect = (
        RuntimeError("API unavailable")
    )

    result = run_handler(data)

    assert_fallback(result)


def test_invalid_json(data, mock_client):

    _, client = mock_client

    client.models.generate_content.return_value.text = (
        "Invalid JSON response"
    )

    assert_fallback(run_handler(data))


def test_missing_required_field(
    data, ai_response, mock_client
):

    del ai_response["root_cause"]

    set_response(mock_client, ai_response)

    assert_fallback(run_handler(data))


def test_empty_resolution_steps(
    data, ai_response, mock_client
):

    ai_response["resolution_steps"] = []

    set_response(mock_client, ai_response)

    assert_fallback(run_handler(data))


def test_invalid_resolution_steps_type(
    data, ai_response, mock_client
):

    ai_response["resolution_steps"] = "Verify invoice"

    set_response(mock_client, ai_response)

    assert_fallback(run_handler(data))


def test_empty_summary(data, ai_response, mock_client):

    ai_response["summary"] = "   "

    set_response(mock_client, ai_response)

    assert_fallback(run_handler(data))


def test_invalid_response_structure(data, mock_client):

    set_response(mock_client, ["Invalid response"])

    assert_fallback(run_handler(data))


def test_fallback_preserves_risk_evidence(
    data, mock_client
):

    _, client = mock_client

    client.models.generate_content.side_effect = (
        RuntimeError("Connection failed")
    )

    result = run_handler(data)

    assert_fallback(result)

    assert "Bank details mismatch." in result["root_cause"]
    assert result["priority"] == "CRITICAL"
    assert "Do not release payment" in result["recommended_action"]

def test_contradictory_explanation_cannot_release_payment(data, ai_response, mock_client):
    ai_response["summary"] = "The invoice is eligible for payment."
    set_response(mock_client, ai_response)
    result = run_handler(data)
    assert result["summary"] != ai_response["summary"]
    assert result["requires_review"] is True
    assert result["payment_decision"] == "BLOCKED"
