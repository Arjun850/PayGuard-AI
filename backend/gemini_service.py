import os
import json
import time
from decimal import Decimal

import httpx
import httpx2

from google import genai
from google.genai import types, errors

from backend import config
from backend.api_budget import API_BUDGET


REQUEST_TIMEOUT_MS = 12000
PRIMARY_MAX_RETRIES = 2

RETRYABLE_CODES = {
    408, 500, 502, 503, 504
}

MODEL_SWITCH_CODES = {
    404, 429
}


class GeminiServiceError(RuntimeError):

    def __init__(self, message, attempts=None):
        super().__init__(message)
        self.attempts = attempts or []


def configured_models():

    candidates = [
        os.getenv("GEMINI_MODEL", "").strip(),
        os.getenv("GEMINI_FALLBACK_MODEL", "").strip(),
        os.getenv(
            "GEMINI_SECONDARY_FALLBACK_MODEL", ""
        ).strip(),
    ]

    return list(dict.fromkeys(
        model for model in candidates if model
    ))


def classify_error(error):

    if isinstance(error, errors.APIError):

        code = getattr(error, "code", None)

        if code in RETRYABLE_CODES:
            return "RETRY", f"HTTP_{code}"

        if code in MODEL_SWITCH_CODES:
            return "NEXT_MODEL", f"HTTP_{code}"

        return "STOP", f"HTTP_{code}"

    if isinstance(
        error,
        (TimeoutError, httpx.TimeoutException, httpx2.TimeoutException)
    ):
        return "RETRY", "TIMEOUT"

    if isinstance(
        error,
        (ConnectionError, httpx.TransportError, httpx2.TransportError)
    ):
        return "RETRY", "CONNECTION_ERROR"

    return "STOP", "UNEXPECTED_ERROR"


def reject_invalid_constant(value):
    raise ValueError("Invalid JSON numeric constant.")


def generate_json(
    contents,
    temperature=0,
    *,
    system_instruction=None,
    response_schema=None,
    exact_decimal=False,
):

    api_key = os.getenv(
        "GEMINI_API_KEY", ""
    ).strip()

    primary_model = os.getenv(
        "GEMINI_MODEL", ""
    ).strip()

    models = configured_models()

    if not api_key or not primary_model:
        raise GeminiServiceError(
            "Gemini configuration is missing."
        )

    try:
        request_limit = int(
            os.getenv("GEMINI_REQUEST_LIMIT", "100")
        )
        if not 1 <= request_limit <= 1000:
            raise ValueError()
    except ValueError:
        raise GeminiServiceError(
            "Invalid API usage limit configuration."
        ) from None

    attempts = []

    try:
        client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=REQUEST_TIMEOUT_MS,
                retry_options=types.HttpRetryOptions(
                    attempts=1
                ),
            ),
        )

    except Exception:
        raise GeminiServiceError(
            "Gemini client initialization failed."
        ) from None

    try:

        for model_index, model in enumerate(models):

            max_attempts = (
                PRIMARY_MAX_RETRIES + 1
                if model_index == 0 else 1
            )

            for attempt in range(max_attempts):

                if not API_BUDGET.reserve(request_limit):
                    attempts.append({
                        "model": model,
                        "status": "SKIPPED",
                        "reason": "API_BUDGET_EXHAUSTED",
                        "elapsed_ms": 0,
                    })
                    raise GeminiServiceError(
                        "API request limit reached.",
                        attempts,
                    )


                started_at = time.perf_counter()

                try:

                    response = client.models.generate_content(
                        model=model,
                        contents=contents,
                        config=types.GenerateContentConfig(
                            temperature=temperature,
                            response_mime_type="application/json",
                            system_instruction=system_instruction,
                            response_schema=response_schema,
                        ),
                    )

                except Exception as error:

                    action, reason = classify_error(error)

                    attempts.append({
                        "model": model,
                        "status": "FAILED",
                        "reason": reason,
                        "elapsed_ms": int(
                            (time.perf_counter() - started_at)
                            * 1000
                        ),
                    })

                    if action == "STOP":
                        raise GeminiServiceError(
                            "Gemini request failed safely.",
                            attempts,
                        ) from None

                    if (
                        action == "RETRY"
                        and attempt + 1 < max_attempts
                    ):
                        time.sleep(0.5 * (2 ** attempt))
                        continue

                    break

                try:

                    if not response.text:
                        raise ValueError("Empty response.")

                    result = json.loads(
                        response.text,
                        parse_constant=reject_invalid_constant,
                        parse_float=Decimal if exact_decimal else float,
                    )

                    if not isinstance(result, dict):
                        raise ValueError(
                            "Expected a JSON object."
                        )

                except (ValueError, TypeError):

                    attempts.append({
                        "model": model,
                        "status": "FAILED",
                        "reason": "INVALID_JSON",
                        "elapsed_ms": int(
                            (time.perf_counter() - started_at)
                            * 1000
                        ),
                    })

                    break

                attempts.append({
                    "model": model,
                    "status": "SUCCESS",
                    "elapsed_ms": int(
                        (time.perf_counter() - started_at)
                        * 1000
                    ),
                })

                metadata = {
                    "model_used": model,
                    "fallback_used": model_index > 0,
                    "attempt_count": len(attempts),
                    "attempts": attempts,
                }

                return result, metadata

        raise GeminiServiceError(
            "All configured Gemini models failed.",
            attempts,
        )

    finally:

        try:
            client.close()
        except Exception:
            pass
