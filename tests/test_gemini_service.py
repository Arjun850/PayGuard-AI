from unittest.mock import MagicMock

import pytest

from google.genai import errors

from backend import gemini_service as service


@pytest.fixture
def mock_gemini(monkeypatch):

    monkeypatch.setenv(
        "GEMINI_API_KEY", "synthetic-test-key"
    )
    monkeypatch.setenv(
        "GEMINI_MODEL", "primary-model"
    )
    monkeypatch.setenv(
        "GEMINI_FALLBACK_MODEL", "fallback-model"
    )
    monkeypatch.setenv(
        "GEMINI_SECONDARY_FALLBACK_MODEL",
        "secondary-model"
    )

    client = MagicMock()
    constructor = MagicMock(return_value=client)

    monkeypatch.setattr(
        service.genai, "Client", constructor
    )

    monkeypatch.setattr(
        service.time, "sleep", MagicMock()
    )

    client.models.generate_content.return_value.text = (
        '{"invoice_number": "TEST-001"}'
    )

    return constructor, client


def response(value='{"invoice_number": "TEST-001"}'):
    result = MagicMock()
    result.text = value
    return result


def api_error(code):
    return errors.ClientError(
        code,
        {
            "error": {
                "code": code,
                "message": "Simulated API failure",
            }
        },
    )


def test_primary_model_success(mock_gemini):

    constructor, client = mock_gemini

    result, metadata = service.generate_json(
        "Synthetic invoice"
    )

    assert result["invoice_number"] == "TEST-001"
    assert metadata["model_used"] == "primary-model"
    assert metadata["fallback_used"] is False
    assert metadata["attempt_count"] == 1

    options = constructor.call_args.kwargs[
        "http_options"
    ]

    assert options.timeout == 12000
    assert options.retry_options.attempts == 1

    client.close.assert_called_once()


def test_timeout_retry_success(mock_gemini):

    _, client = mock_gemini

    client.models.generate_content.side_effect = [
        TimeoutError("Simulated timeout"),
        TimeoutError("Simulated timeout"),
        response(),
    ]

    _, metadata = service.generate_json("Test")

    assert metadata["model_used"] == "primary-model"
    assert metadata["attempt_count"] == 3

    assert [
        call.args[0]
        for call in service.time.sleep.call_args_list
    ] == [0.5, 1.0]


def test_timeout_switches_to_fallback(mock_gemini):

    _, client = mock_gemini

    client.models.generate_content.side_effect = [
        TimeoutError(),
        TimeoutError(),
        TimeoutError(),
        response(),
    ]

    _, metadata = service.generate_json("Test")

    assert metadata["model_used"] == "fallback-model"
    assert metadata["fallback_used"] is True
    assert metadata["attempt_count"] == 4


def test_rate_limit_switches_model(mock_gemini):

    _, client = mock_gemini

    client.models.generate_content.side_effect = [
        api_error(429),
        response(),
    ]

    _, metadata = service.generate_json("Test")

    assert metadata["model_used"] == "fallback-model"
    assert metadata["attempt_count"] == 2

    assert metadata["attempts"][0]["reason"] == (
        "HTTP_429"
    )

    service.time.sleep.assert_not_called()


def test_secondary_fallback(mock_gemini):

    _, client = mock_gemini

    client.models.generate_content.side_effect = [
        api_error(429),
        api_error(404),
        response(),
    ]

    _, metadata = service.generate_json("Test")

    assert metadata["model_used"] == "secondary-model"
    assert metadata["attempt_count"] == 3


def test_authentication_failure_stops(mock_gemini):

    _, client = mock_gemini

    client.models.generate_content.side_effect = (
        api_error(401)
    )

    with pytest.raises(service.GeminiServiceError):
        service.generate_json("Test")

    assert client.models.generate_content.call_count == 1


def test_all_models_fail_safely(mock_gemini):

    _, client = mock_gemini

    client.models.generate_content.side_effect = (
        TimeoutError("Private diagnostic details")
    )

    with pytest.raises(
        service.GeminiServiceError
    ) as exc:

        service.generate_json("Test")

    assert client.models.generate_content.call_count == 5
    assert len(exc.value.attempts) == 5

    assert "Private diagnostic details" not in str(
        exc.value
    )

    client.close.assert_called_once()


def test_invalid_json_uses_fallback(mock_gemini):

    _, client = mock_gemini

    client.models.generate_content.side_effect = [
        response("Invalid JSON"),
        response(),
    ]

    _, metadata = service.generate_json("Test")

    assert metadata["model_used"] == "fallback-model"

    assert metadata["attempts"][0]["reason"] == (
        "INVALID_JSON"
    )


def test_duplicate_models_removed(
    mock_gemini, monkeypatch
):

    monkeypatch.setenv(
        "GEMINI_FALLBACK_MODEL", "primary-model"
    )

    assert service.configured_models() == [
        "primary-model",
        "secondary-model",
    ]


def test_missing_configuration(
    mock_gemini, monkeypatch
):

    constructor, _ = mock_gemini

    monkeypatch.setenv("GEMINI_API_KEY", "")

    with pytest.raises(service.GeminiServiceError):
        service.generate_json("Test")

    constructor.assert_not_called()


def test_unexpected_error_stops_safely(mock_gemini):

    _, client = mock_gemini

    client.models.generate_content.side_effect = (
        RuntimeError("Unexpected failure")
    )

    with pytest.raises(service.GeminiServiceError):
        service.generate_json("Test")

    assert client.models.generate_content.call_count == 1


@pytest.mark.parametrize(
    "error_name,expected_reason",
    [
        ("ReadTimeout", "TIMEOUT"),
        ("ConnectTimeout", "TIMEOUT"),
        ("ConnectError", "CONNECTION_ERROR"),
    ],
)
def test_sdk_transport_error_classification(
    error_name, expected_reason
):
    import httpx2
    from backend.gemini_service import classify_error

    error = getattr(httpx2, error_name)(
        "Simulated SDK network failure"
    )

    assert classify_error(error) == (
        "RETRY", expected_reason
    )


def test_sdk_timeout_activates_model_fallback(monkeypatch):
    import httpx2
    from unittest.mock import MagicMock
    from backend import gemini_service

    monkeypatch.setenv(
        "GEMINI_API_KEY", "synthetic-test-key"
    )
    monkeypatch.setenv(
        "GEMINI_MODEL", "test-primary"
    )
    monkeypatch.setenv(
        "GEMINI_FALLBACK_MODEL", "test-fallback"
    )
    monkeypatch.setenv(
        "GEMINI_SECONDARY_FALLBACK_MODEL", ""
    )

    client = MagicMock()

    response = MagicMock()
    response.text = '{"verified": true}'

    client.models.generate_content.side_effect = [
        httpx2.ReadTimeout("Timeout 1"),
        httpx2.ReadTimeout("Timeout 2"),
        httpx2.ReadTimeout("Timeout 3"),
        response,
    ]

    monkeypatch.setattr(
        gemini_service.genai,
        "Client",
        MagicMock(return_value=client),
    )

    monkeypatch.setattr(
        gemini_service.time,
        "sleep",
        MagicMock(),
    )

    result, metadata = gemini_service.generate_json(
        contents="Synthetic invoice test"
    )

    assert result["verified"] is True
    assert metadata["fallback_used"] is True
    assert metadata["model_used"] == "test-fallback"
    assert metadata["attempt_count"] == 4
